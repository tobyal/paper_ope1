"""Fail-closed final calendar, quality, provenance and version acceptance.

This operates only on existing verified production data. It never downloads,
fills missing observations, changes the research domain or performs inference.
The READY version is the last atomic write after all acceptance gates pass.
"""
import argparse,contextlib,datetime as dt,importlib.metadata,json,os,platform,re,subprocess,sys,tarfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import numpy as np,pandas as pd,pyarrow.parquet as pq,yaml
from common import ROOT,META,REPORT,hash_file,save_json,process_lock,now
from stage1c_native_support import BASE
from forest_spatial_index import map_year
from runtime_paths import resolve_historical_path

OUT=META/'final_dataset_v1';Q=BASE/'quality_control'
TABLES=['forest_grid_attributes','climate_daily','hydrology_pentad','ecological_timeseries',
        'forest_annual_attributes','disturbance_history','sif_validation']

def calendar():
    return [str(dt.date(y,1,1)+dt.timedelta(days=d)) for y in range(2003,2021)
            for d in range(0,(dt.date(y+1,1,1)-dt.date(y,1,1)).days,8)]

def preflight():
    dates=calendar();fire=[f'{y}-{m:02d}-01' for y in range(2000,2021) for m in range(11 if y==2000 else 1,13)]
    pending={}
    checks={
      'ecological_dates':[(d,BASE/'ecological_timeseries'/f'year={d[:4]}'/(d+'.parquet'),Q/'modis/date_receipts'/(d+'.json')) for d in dates],
      'fire_months':[(d,BASE/'disturbance_history/kind=fire'/f'year={d[:4]}'/(d+'.parquet'),Q/'D8/dates'/(d+'.json')) for d in fire]}
    for name,items in checks.items():
        pending[name]=[d for d,p,r in items if not p.exists() or not r.exists()]
    required=[Q/'climate/processing_calendar_complete.json',Q/'D6/completion.json',Q/'D8/completion.json',
       Q/'static_aggregation/D7/completion.json',Q/'static_aggregation/D9/completion.json',Q/'gpp_repair_2014/ecology_complete.json']
    pending['completion_receipts']=[str(p.relative_to(ROOT)) for p in required if not p.exists()]
    return pending

def group_partition(path,groups,date=None):
    f=pd.read_parquet(path)
    if len(f)!=len(groups) or f.duplicated(['grid_id','forest_type']).any():raise ValueError('Incomplete/duplicate group keys: '+str(path))
    idx=pd.MultiIndex.from_frame(f[['grid_id','forest_type']]);expected=pd.MultiIndex.from_frame(groups[['grid_id','forest_type']])
    if not idx.sort_values().equals(expected.sort_values()):raise ValueError('Group foreign key mismatch: '+str(path))
    if date is not None and not f.date.eq(date).all():raise ValueError('Time partition mismatch: '+str(path))
    if date is not None and 'forest_map_year' in f and not f.forest_map_year.eq(map_year(int(date[:4]))).all():raise ValueError('Historical identity mismatch')
    if 'processing_calendar_complete' in f and not f.processing_calendar_complete.all():raise ValueError('Unprocessed rows cannot be frozen')
    return f

def ecological_numerics(f,date):
    area=f.target_area_m2;start=dt.date.fromisoformat(date);gend=min(start+dt.timedelta(days=7),dt.date(start.year,12,31))
    if not f.period_start.eq(date).all() or not f.gpp_period_end.eq(str(gend)).all() or not f.period_days.eq((gend-start).days+1).all():raise ValueError('Ecological source support changed')
    if not f.evi_source_period_days.eq(8).all() or not f.evi_analysis_period_end.eq(str(min(start+dt.timedelta(days=7),dt.date(2020,12,31)))).all():raise ValueError('EVI period support changed')
    for prefix in ['evi','gpp','joint_evi','joint_gpp']:
        w=f[prefix+'_weight_sum'];sx=f[prefix+'_weighted_sum'];sx2=f[prefix+'_weighted_sum_of_squares'];mean=sx.div(w.where(w>0))
        if not np.allclose(w,f[prefix+'_valid_area_m2'],rtol=0,atol=1e-8):raise ValueError('Ecological weight/area mismatch')
        if not np.allclose(mean,f[prefix+'_weighted_mean'],rtol=1e-8,atol=1e-7,equal_nan=True):raise ValueError('Ecological weighted mean inconsistent')
        sd=np.sqrt(np.maximum(0,sx2.div(w.where(w>0))-mean*mean))
        if not np.allclose(sd,f[prefix+'_weighted_std'],rtol=1e-8,atol=1e-7,equal_nan=True):raise ValueError('Ecological second moment inconsistent')
        fraction=w.div(area.where(area>0));sufficient=(area>0)&(fraction>=.5)
        if not np.allclose(fraction,f[prefix+'_valid_area_fraction'],rtol=1e-12,atol=1e-12,equal_nan=True) or not sufficient.eq(f[prefix+'_sufficient_valid_forest_area']).all():raise ValueError('Ecological area threshold inconsistent')
        if 'gpp' in prefix:
            if not np.allclose(mean/f.gpp_period_days,f[prefix+'_daily_mean'],rtol=1e-8,atol=1e-7,equal_nan=True):raise ValueError('GPP composite-rate conversion inconsistent')
            if ((mean<0)|(mean>3+1e-10)).any():raise ValueError('GPP exceeds retained native valid range')
        else:
            valid=w>0;lo=f[prefix+'_observation_doy_min'];hi=f[prefix+'_observation_doy_max']
            last=(gend if prefix=='joint_evi' else min(start+dt.timedelta(days=7),dt.date(2020,12,31)))-dt.date(start.year,1,1)
            if ((lo[valid]<start.timetuple().tm_yday)|(hi[valid]>last.days+1)|(hi[valid]<lo[valid])).any():raise ValueError('Ecological observations exceed actual temporal support')
    if not np.allclose(f.joint_evi_valid_area_m2,f.joint_gpp_valid_area_m2,rtol=0,atol=1e-6):raise ValueError('EVI/GPP joint support differs')
    for prefix in ['evi','gpp']:
        if (f['joint_'+prefix+'_valid_area_m2']>f[prefix+'_valid_area_m2']+1e-3).any():raise ValueError('Common support exceeds individual support')

def audit_published_ecology():
    from stage1c_freeze_guard import require_unfrozen
    require_unfrozen()
    groups=pd.read_parquet(OUT/'forest_group_registry.parquet');revision=hash_file(__file__);count=0
    for path in sorted((BASE/'ecological_timeseries').rglob('*.parquet')):
        receipt=Q/'modis/date_receipts'/(path.stem+'.json')
        if not receipt.exists():continue  # Atomic publication may be in progress.
        proof=json.loads(receipt.read_text());sha=hash_file(path)
        if sha!=proof['sha256']:raise ValueError('Ecological partition checksum mismatch')
        destination=Q/'final_acceptance/ecological_numerics'/revision/(sha+'.json')
        if not destination.exists():
            frame=group_partition(path,groups,path.stem);ecological_numerics(frame,path.stem)
            save_json(destination,{'status':'PASS','date':path.stem,'path':str(path.relative_to(ROOT)),'sha256':sha,'rows':len(frame),'audit_revision':revision})
        count+=1
    print('PUBLISHED_ECOLOGICAL_NUMERICS_VERIFIED',count,flush=True)
    return count

def audit_auxiliary(groups,include=None):
    rows=[]
    specifications=[]
    for y in range(2003,2021):specifications.append(('D6',str(y),BASE/'forest_annual_attributes'/f'year={y}'/'landcover.parquet',f'{y}-01-01',['classified_valid_area_m2']))
    for y in range(2000,2021):
        for m in range(11 if y==2000 else 1,13):
            d=f'{y}-{m:02d}-01';specifications.append(('D8',d,BASE/'disturbance_history/kind=fire'/f'year={y}'/(d+'.parquet'),d,['valid_observed_area_m2']))
    for y in range(2001,2021):specifications.append(('D9',str(y),BASE/'disturbance_history/kind=forest_loss'/f'year={y}'/'loss.parquet',f'{y}-01-01',['valid_land_area_m2']))
    for y in range(1990,2021,5):specifications.append(('D7',str(y),BASE/'forest_annual_attributes/terrain'/f'forest_map_year={y}'/'terrain.parquet',None,['elevation_valid_area_m2','slope_valid_area_m2']))
    for dataset,period,path,date,area_columns in specifications:
        if include is not None and dataset not in include:continue
        f=group_partition(path,groups,date)
        for kind,part in f.groupby('forest_type'):
            eligible=part.eligible_at_map_year.to_numpy(bool);target=part.target_area_m2.to_numpy(float)
            for col in area_columns:
                values=part[col].to_numpy(float)
                if not np.isfinite(values).all() or np.any(values<-.001) or np.any(values>target+np.maximum(1,target*1e-6)):raise ValueError('Auxiliary area conservation failed')
                rows.append({'dataset':dataset,'period':period,'forest_type':kind,'variable':col,
                  'processed_groups':len(part),'eligible_groups':int(eligible.sum()),'eligible_observed_groups':int(((values>0)&eligible).sum()),
                  'eligible_target_area_m2':float(target[eligible].sum()),'eligible_observed_area_m2':float(values[eligible].sum())})
    name='auxiliary_coverage.csv' if include is None else 'auxiliary_coverage_'+('_'.join(sorted(include)))+'.csv'
    pd.DataFrame(rows).to_csv(OUT/name,index=False)
    return sum(include is None or s[0] in include for s in specifications)

def audit_pentads(grid):
    index=pd.Index(grid.grid_id);records=[]
    for year in range(1981,2021):
        counts=np.zeros((len(index),73),dtype=np.uint8)
        for path in sorted((BASE/'hydrology_pentad'/f'year={year}').glob('*.parquet')):
            f=pd.read_parquet(path);r=index.get_indexer(f.grid_id);c=f.pentad.to_numpy(int)-1
            if np.any(r<0) or np.any((c<0)|(c>=73)):raise ValueError('Pentad foreign key/calendar invalid')
            if not f.calendar_complete.all():raise ValueError('Pentad processing calendar incomplete')
            expected_days=np.where(c==72,(dt.date(year+1,1,1)-dt.date(year,1,1)).days-360,5)
            starts=pd.Timestamp(year,1,1)+pd.to_timedelta(c*5,unit='D')
            if not np.array_equal(f.period_days,expected_days) or not np.array_equal(f.period_start,starts.strftime('%Y-%m-%d')):raise ValueError('Pentad support changed')
            if not np.array_equal(f.period_end,(starts+pd.to_timedelta(expected_days-1,unit='D')).strftime('%Y-%m-%d')):raise ValueError('Pentad end support changed')
            for col in [c for c in f if c.endswith('_valid_days')]:
                root=col.removesuffix('_valid_days');valid=f[col].to_numpy()
                if np.any((valid<0)|(valid>expected_days)):raise ValueError('Invalid pentad valid-day count')
                for stat in ['_mean','_sum']:
                    if root+stat in f and not f.loc[valid<expected_days,root+stat].isna().all():raise ValueError('Partial pentad observation was filled')
            np.add.at(counts,(r,c),1)
        if not np.all(counts==1):raise ValueError('Pentad national per-grid calendar incomplete or duplicated')
        records.append({'year':year,'grid_count':len(index),'periods_per_grid':73,'keys_verified':int(counts.sum())})
    save_json(OUT/'pentad_key_audit.json',{'status':'PASS','years':records})

def forest_and_sif_keys(grid):
    attributes=pd.concat([pd.read_parquet(p) for p in (BASE/'forest_grid_attributes').rglob('*.parquet')],ignore_index=True)
    if attributes.duplicated(['grid_id','forest_map_year']).any():raise ValueError('Duplicate candidate forest identity')
    sample=[]
    for year in range(1990,2021,5):
        f=attributes[attributes.forest_map_year==year];selected=f[f.grid_id.isin(grid.grid_id)]
        if set(selected.grid_id)!=set(grid.grid_id):raise ValueError('Selected forest identity calendar incomplete')
        sample.append({'forest_map_year':year,'candidate_grids':f.grid_id.nunique(),'acquisition_grids':len(selected),
           'natural_eligible_grids':int(selected.natural_eligible.sum()),'planted_eligible_grids':int(selected.planted_eligible.sum()),
           'both_types_eligible_grids':int((selected.natural_eligible&selected.planted_eligible).sum()),
           'natural_eligible_target_area_m2':float(selected.loc[selected.natural_eligible,'natural_mapped_area'].sum()),
           'planted_eligible_target_area_m2':float(selected.loc[selected.planted_eligible,'planted_mapped_area'].sum())})
    pd.DataFrame(sample).to_csv(REPORT/'national_forest_sample_statistics.csv',index=False)
    expected={d for d in calendar() if d>='2018-05-01'};actual=set()
    for path in (BASE/'sif_validation').rglob('*.parquet'):
        f=pd.read_parquet(path);dates=f.date.unique()
        if len(dates)!=1 or dates[0] in actual or len(f)!=len(grid) or f.grid_id.duplicated().any() or set(f.grid_id)!=set(grid.grid_id):raise ValueError('SIF native grid/date keys invalid')
        actual.add(dates[0])
    if actual!=expected:raise ValueError('SIF 123-period calendar differs from approved source extent')
    save_json(OUT/'forest_sif_key_audit.json',{'status':'PASS','candidate_grid_map_records':len(attributes),'map_epochs':7,'sif_periods':len(actual)})

def verify_receipt_payloads():
    checked={}
    def verify(path,expected):
        p=Path(path)
        p=resolve_historical_path(p if p.is_absolute() or ':/' in str(p).replace('\\','/') else ROOT/p)
        if str(p) in checked:
            if checked[str(p)]!=expected:raise ValueError('Conflicting immutable source checksums')
            return
        if not p.is_file() or hash_file(p)!=expected:raise ValueError('Receipt payload checksum mismatch: '+str(p))
        checked[str(p)]=expected
    for receipt in Q.rglob('*.json'):
        if Q/'national_audit' in receipt.parents:continue
        row=json.loads(receipt.read_text())
        if not isinstance(row,dict):continue
        if row.get('output_path') and row.get('output_sha256'):verify(row['output_path'],row['output_sha256'])
        if isinstance(row.get('path'),str) and row.get('sha256'):verify(row['path'],row['sha256'])
        if row.get('sha256') and receipt.with_suffix('.parquet').exists():verify(receipt.with_suffix('.parquet'),row['sha256'])
    for receipt in (ROOT/'data/raw').rglob('*.verified.json'):
        row=json.loads(receipt.read_text());payload=receipt.with_name(receipt.name.removesuffix('.verified.json'))
        if row.get('sha256'):verify(payload,row['sha256'])
    save_json(OUT/'receipt_payload_integrity.json',{'status':'PASS','unique_payloads_checked':len(checked),'all_original_receipts_preserved':True})
    return len(checked)

def ecological_availability(groups):
    spatial=pd.read_parquet(OUT/'geographic_reporting_regions.parquet')
    joined=groups.merge(spatial,on='grid_id',validate='many_to_one');rows=[];warnings=[];severe=[];national=[]
    climate={year:pd.read_parquet(OUT/'grid_coverage/climate'/f'{year}.parquet') for year in range(1981,2021)}
    complete_baseline=set(spatial.grid_id)
    for frame in climate.values():complete_baseline.intersection_update(frame.loc[frame.source_complete_days==frame.expected_days,'grid_id'])
    daily=pd.concat(climate.values(),ignore_index=True)
    daily['incomplete_year']=daily.source_complete_days<daily.expected_days
    daily['no_complete_day_year']=daily.source_complete_days==0
    gaps=daily.groupby('grid_id').agg(expected_days=('expected_days','sum'),processed_days=('processed_days','sum'),
       complete_seven_variable_days=('source_complete_days','sum'),years_with_incomplete_fields=('incomplete_year','sum'),
       years_without_a_complete_seven_variable_day=('no_complete_day_year','sum')).reset_index()
    gaps=gaps[gaps.complete_seven_variable_days<gaps.expected_days].merge(spatial,on='grid_id',validate='one_to_one')
    gaps['missing_semantics']='Native source field incompleteness retained; not unprocessed, not interpolated; cause not inferred from location alone.'
    gaps.to_csv(OUT/'D2_systematic_source_gaps.csv',index=False)
    for year in range(2003,2021):
        for metric in ['evi','gpp','joint']:
            f=pd.read_parquet(OUT/'grid_coverage'/metric/f'{year}.parquet')
            if not f.processed_periods.eq(46).all() or f.unprocessed_periods.ne(0).any():raise ValueError('Unprocessed ecological calendar')
            f=f.merge(joined[['group_index','reporting_region','reporting_spatial_block']],on='group_index',validate='one_to_one')
            complete_year=set(climate[year].loc[climate[year].source_complete_days==climate[year].expected_days,'grid_id'])
            f['complete_climate_year']=f.grid_id.isin(complete_year)
            f['complete_climate_1981_2020']=f.grid_id.isin(complete_baseline)
            # Available means >=1 eligible observation with the pre-existing
            # 50% valid forest-area rule. This is not a recovery-study sample rule.
            f['available']=f.eligible_sufficient_area_periods>0
            for (region,kind),part in f.groupby(['reporting_region','forest_type']):
                count=int(part.loc[part.available,'grid_id'].nunique())
                rows.append({'year':year,'metric':metric,'reporting_region':region,'forest_type':kind,
                  'independent_acquisition_grids':part.grid_id.nunique(),'eligible_available_grids':count,
                  'eligible_processed_periods':int(part.eligible_processed_periods.sum()),
                  'eligible_sufficient_area_periods':int(part.eligible_sufficient_area_periods.sum()),
                  'available_ecology_and_complete_climate_year_grids':int(part.loc[part.available&part.complete_climate_year,'grid_id'].nunique()),
                  'available_ecology_and_complete_climate_1981_2020_grids':int(part.loc[part.available&part.complete_climate_1981_2020,'grid_id'].nunique()),
                  'below_100_grid_coverage_warning':count<100})
                if count<100:warnings.append({'year':year,'metric':metric,'region':region,'forest_type':kind,'available_grids':count})
            for kind,part in f.groupby('forest_type'):
                count=part.loc[part.available,'grid_id'].nunique();regions=part.loc[part.available,'reporting_region'].nunique()
                eligible=part[part.eligible_processed_periods>0];periods=eligible.eligible_sufficient_area_periods
                national.append({'year':year,'metric':metric,'forest_type':kind,'eligible_grids':len(eligible),
                   'grids_with_any_sufficient_observation':int(count),'regions_with_observations':int(regions),
                   'eligible_processed_observations':int(eligible.eligible_processed_periods.sum()),'eligible_sufficient_observations':int(periods.sum()),
                   'grids_at_least_6_periods':int((periods>=6).sum()),'grids_at_least_12_periods':int((periods>=12).sum()),
                   'grids_at_least_23_periods':int((periods>=23).sum()),'grids_at_least_35_periods':int((periods>=35).sum()),
                   'grids_any_ecology_and_complete_climate_year':int(((periods>0)&eligible.complete_climate_year).sum()),
                   'grids_12_ecological_periods_and_complete_climate_1981_2020':int(((periods>=12)&eligible.complete_climate_1981_2020).sum()),
                   'sufficient_periods_q10':float(periods.quantile(.10)) if len(periods) else None,
                   'sufficient_periods_median':float(periods.median()) if len(periods) else None,
                   'sufficient_periods_q90':float(periods.quantile(.90)) if len(periods) else None})
                # Conservative readiness warning gate, never a significance or
                # scientific sample-size guarantee; does not change the domain.
                if count<100 or regions<2:severe.append({'year':year,'metric':metric,'forest_type':kind,'available_grids':int(count),'regions':int(regions)})
            block=f.groupby(['reporting_spatial_block','forest_type']).agg(independent_grids=('grid_id','nunique'),available_grids=('available','sum')).reset_index()
            dest=OUT/'regional_quality'/metric/f'{year}.parquet';dest.parent.mkdir(parents=True,exist_ok=True);block.to_parquet(dest,index=False)
    pd.DataFrame(rows).to_csv(OUT/'regional_ecological_availability.csv',index=False)
    pd.DataFrame(national).to_csv(OUT/'national_ecological_availability.csv',index=False)
    save_json(OUT/'availability_acceptance.json',{'status':'PASS' if not severe else 'INSUFFICIENT_DATA_REQUIRES_REVIEW',
       'definition':'At least one eligible observation satisfying unchanged >=0.5 valid forest-area fraction; not a recovery-study inclusion rule.',
       'readiness_screen':'Each national forest type/year/metric has >=100 available independent grids in >=2 fixed reporting regions. Regional <100 is retained as a warning, not significance.',
       'regional_warnings':warnings,'severe_national_gaps':severe})
    if severe:raise ValueError('Severely limited ecological availability; calendar completeness alone cannot imply READY')
    return rows,warnings

def require_availability_assessment():
    # The numeric warning screen is not sufficient by itself. An evidence-bound
    # data-availability review must assess the full distributions before READY.
    files=['national_ecological_availability.csv','regional_ecological_availability.csv',
           'missing_observations.csv','ecological_missing_run_distribution.csv','spatial_grid_registry.parquet']
    binding={name:hash_file(OUT/name) for name in files};path=OUT/'data_availability_assessment.json'
    if not path.exists():
        save_json(OUT/'availability_review_required.json',{'status':'COVERAGE_REVIEW_REQUIRED','coverage_sha256':binding,
            'purpose':'Assess adequate observed temporal and geographic support from complete availability distributions; do not filter on ecological responses or infer statistical power.'})
        raise RuntimeError('Complete coverage distributions require data-availability assessment before freezing; warning thresholds alone cannot imply readiness')
    review=json.loads(path.read_text())
    if review.get('status')!='PASS' or review.get('coverage_sha256')!=binding or not review.get('rationale') or not review.get('limitations'):
        raise ValueError('Data-availability assessment missing, stale or insufficient')
    return review

def run(script):
    subprocess.run([sys.executable,'-u',str(ROOT/'scripts'/script)],cwd=ROOT,check=True)

def reconcile_2014_repair_status():
    """Preserve the old queue marker and record verified repair completion."""
    dates=[d for d in calendar() if d.startswith('2014-')]
    for date in dates:
        a=json.loads((Q/'gpp_repair_2014/date_receipts'/(date+'.json')).read_text())
        b=json.loads((Q/'modis/date_receipts'/(date+'.json')).read_text())
        if a['sha256']!=b['sha256']:raise ValueError('2014 repaired and ecological receipt checksums disagree')
    marker=Q/'modis/pending_source_repair_2014.json';old_hash=None
    if marker.exists():
        old_hash=hash_file(marker);old=json.loads(marker.read_text())
        if old.get('status')=='REPAIRED_AND_FINAL_NUMERICAL_QA_VERIFIED':return
        history=Q/'modis/status_history'/(old_hash+'.json');history.parent.mkdir(parents=True,exist_ok=True)
        if not history.exists():history.write_bytes(marker.read_bytes())
    complete=Q/'gpp_repair_2014/ecology_complete.json'
    save_json(marker,{'status':'REPAIRED_AND_FINAL_NUMERICAL_QA_VERIFIED','verified_dates':len(dates),
        'qa_unchanged':True,'source':'MODIS/061/MOD17A2HGF via GEE; whole 2014 repair',
        'completion_receipt':str(complete.relative_to(ROOT)),'completion_receipt_sha256':hash_file(complete),
        'superseded_queue_state_sha256':old_hash,'prior_state_preserved':True})

def final_hashes():
    # Exhaustive file hashes for published tables, immutable processing/source
    # receipts, scientific weights and retained source evidence. Secrets and
    # environments are excluded by an explicit directory allow-list.
    folders=[BASE,ROOT/'data/raw',ROOT/'data/processed/stage1b',META,ROOT/'scripts',ROOT/'configs',ROOT/'docs',ROOT/'tests']
    rows=[];seen=set()
    for folder in folders:
        if not folder.exists():continue
        for path in sorted(folder.rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts or path.suffix in ['.pyc','.lock','.tmp','.part']:continue
            if OUT in path.parents or META/'performance' in path.parents:continue
            if Q/'national_audit' in path.parents:continue
            if path.name in ['progress.json','ecology_progress.json'] or path.name.startswith('.'):continue
            name=str(path.relative_to(ROOT))
            if name in seen:continue
            seen.add(name);rows.append({'path':name,'bytes':path.stat().st_size,'sha256':hash_file(path)})
    for name,predicate in [('processing_manifest.jsonl',lambda p:'/quality_control/' in p),('source_provenance.jsonl',lambda p:p.startswith(('data/raw/','data/processed/stage1b/','data/metadata/')) or '/quality_control/' in p)]:
        with (OUT/name).open('w',encoding='utf-8') as out:
            for row in rows:
                if predicate(row['path']):out.write(json.dumps(row|{'record_type':'HASHED_IMMUTABLE_EVIDENCE_REFERENCE'},ensure_ascii=False)+'\n')
    with (OUT/'frozen_file_inventory.jsonl').open('w',encoding='utf-8') as out:
        for row in rows:out.write(json.dumps(row,ensure_ascii=False)+'\n')
    archive=OUT/'frozen_code_and_configuration.tar.gz'
    with tarfile.open(archive,'w:gz') as out:
        for row in rows:
            if row['path'].startswith(('scripts/','configs/','docs/','tests/')):out.add(ROOT/row['path'],arcname=row['path'])
    head=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,text=True,capture_output=True)
    packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions() if d.metadata.get('Name')}
    save_json(OUT/'frozen_execution_environment.json',{'python':sys.version,'platform':platform.platform(),'packages':packages,
       'git_base_commit':head.stdout.strip() if head.returncode==0 else None,'working_code_archive':archive.name,'working_code_archive_sha256':hash_file(archive),
       'working_files_not_assumed_identical_to_git_HEAD':True,'credentials_included':False})
    return rows

def main(check_only=False):
    existing=json.loads((OUT/'dataset_version.json').read_text()) if (OUT/'dataset_version.json').exists() else {}
    if existing.get('frozen'):print('DATASET_ALREADY_FROZEN_NO_MUTATION');return
    pending=preflight()
    save_json(REPORT/'stage1c_final_acceptance_progress.json',{'utc':now(),'status':'WAITING_FOR_COMPLETE_CALENDAR' if any(pending.values()) else 'CALENDAR_FILES_PRESENT_PENDING_FULL_AUDIT','pending':pending})
    if any(pending.values()):print('FINAL_ACCEPTANCE_WAITING',json.dumps({k:len(v) for k,v in pending.items()}));return
    if check_only:print('FINAL_ACCEPTANCE_PREFLIGHT_PASS');return
    locks=[Q/'modis/.writer.lock',Q/'D8/.writer.lock',Q/'D6/.writer.lock',Q/'climate/.writer.lock',
       Q/'gpp_repair_2014/.ecology-writer.lock',Q/'static_aggregation/D7/.writer.lock',Q/'static_aggregation/D9/.writer.lock']
    with contextlib.ExitStack() as stack:
        stack.enter_context(process_lock(OUT/'.final-acceptance.lock',timeout=1))
        for path in locks:stack.enter_context(process_lock(path,timeout=1))
        # All producers have finished and released the same writer locks.
        run('stage1c_progress_report.py');run('stage1c_quality_audit.py');run('stage1c_variable_dictionary.py')
        grid=pd.read_parquet(OUT/'spatial_grid_registry.parquet');groups=pd.read_parquet(OUT/'forest_group_registry.parquet')
        boundary=yaml.safe_load((OUT/'research_boundary.yaml').read_text())
        if boundary.get('status')!='SPATIAL_ACQUISITION_BOUNDARY_FROZEN' or boundary.get('grid_registry_sha256')!=hash_file(OUT/'spatial_grid_registry.parquet') or boundary.get('selected_acquisition_grids')!=len(grid):
            raise ValueError('Predeclared frozen national research boundary changed')
        temporal=pd.read_csv(OUT/'temporal_coverage.csv');missing=pd.read_csv(OUT/'missing_observations.csv')
        if not temporal.processing_calendar_complete.all() or missing.unprocessed_observations.ne(0).any():raise ValueError('Full grid/time calendar not complete')
        if audit_published_ecology()!=828:raise ValueError('Ecological calendar has missing or extra partitions')
        audit_pentads(grid);forest_and_sif_keys(grid);auxiliary_count=audit_auxiliary(groups)
        payload_count=verify_receipt_payloads()
        reconcile_2014_repair_status()
        availability,warnings=ecological_availability(groups)
        assessment=require_availability_assessment()
        run('stage1c_performance_report.py');run('stage1c_valid_throughput.py');run('stage1c_recovery_report.py')
        dictionary=yaml.safe_load((OUT/'variable_dictionary.yaml').read_text())
        if dictionary['unreviewed_numeric_fields']:raise ValueError('Variable units not completely reviewed')
        decision=json.loads((OUT/'D5_final_decision.json').read_text())
        if decision.get('status')!='NOT_ADOPTED' or decision.get('mixed_versions') is not False:raise ValueError('D5 adoption decision unresolved or mixed versions')
        boundary.update(full_dataset_status='FINAL_DATASET_READY',dataset_frozen=True)
        (OUT/'research_boundary.yaml').write_text(yaml.safe_dump(boundary,allow_unicode=True,sort_keys=False),encoding='utf-8')
        dictionary['version_state']='FROZEN';(OUT/'variable_dictionary.yaml').write_text(yaml.safe_dump(dictionary,allow_unicode=True,sort_keys=False),encoding='utf-8')
        registry=yaml.safe_load((OUT/'dataset_registry.yaml').read_text());registry['freeze_state']='FROZEN'
        (OUT/'dataset_registry.yaml').write_text(yaml.safe_dump(registry,allow_unicode=True,sort_keys=False),encoding='utf-8')
        files=final_hashes()
        quality=pd.read_csv(OUT/'data_quality_summary.csv');quality['status']='PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT';quality.to_csv(OUT/'data_quality_summary.csv',index=False)
        stamp=now();audit={'status':'PASS','completed_utc':stamp,'code_sha256':hash_file(__file__),'calendar_complete':True,
          'auxiliary_group_partitions_verified':auxiliary_count,'frozen_file_count':len(files),'regional_coverage_warning_count':len(warnings),
          'source_and_checkpoint_payloads_reverified':payload_count,
          'data_availability_assessment_sha256':hash_file(OUT/'data_availability_assessment.json'),
          'scientific_experiments_performed':False,'D5':'NOT_ADOPTED','no_missing_value_imputation':True}
        save_json(OUT/'final_acceptance_audit.json',audit)
        version=json.loads((OUT/'dataset_version.json').read_text())|{'generated_utc':stamp,'status':'FINAL_DATASET_READY','frozen':True,'scientific_experiments_allowed':True,
          'final_acceptance_audit_complete':True,'ecological_dates_published':828,'fire_months_published':242,'landcover_years_published':18,
          'acceptance_audit_sha256':hash_file(OUT/'final_acceptance_audit.json'),
          'reason':'Complete national calendars, per-grid/type/year QA, immutable source/code inventory and final acceptance passed.'}
        text=f'# Stage 1C 最终验收\n\nFINAL_DATASET_READY\n\n验收完成 UTC：{stamp}。全部全国处理日历已完成；逐网格、逐森林类型和逐年份质量审计、主键及历史身份检查通过。生态 828 期、火灾 242 月、土地覆盖 18 年；完整气象 1981–2020 与 SIF 既定 123 期均纳入验收。\n\nD5 明确不采用。自然源缺测、QA 拒绝及有效森林面积不足均保留。区域覆盖预警 {len(warnings)} 项，详见 regional_ecological_availability.csv；100 个网格是覆盖预警参考，不是统计显著性保证。未开展科学实验。\n\n正式数据：`{BASE}`。冻结元数据：`{OUT}`。代码、来源、处理证据及 SHA-256 清单已冻结。\n'
        (REPORT/'final_dataset_readiness.md').write_text(text,encoding='utf-8')
        (REPORT/'stage1c_final_report.md').write_text(text+'\n全部已知科学限制见 final_dataset_limitations.md，质量明细见 final_data_quality_report.md。\n',encoding='utf-8')
        (REPORT/'final_data_quality_report.md').write_text(text+'\n'+quality.to_string(index=False)+'\n\n缺测分布见 missing_observations.csv 和 ecological_missing_run_distribution.csv；辅助变量覆盖见 auxiliary_coverage.csv。完整气象源字段、系统性缺失和保留异常的计数见 stage1c_climate_source_quality.md 及同名 JSON 证据。\n',encoding='utf-8')
        limitation=REPORT/'final_dataset_limitations.md'
        limitation.write_text(limitation.read_text(encoding='utf-8').replace('- 全国数据仍在建设，尚未完成的分区不能解释为自然缺测；禁止据此启动科学实验。','- 全国处理日历已完成；源缺测、QA 拒绝和有效面积不足继续保留。数据就绪不保证任何后续假设检验的效力。'),encoding='utf-8')
        (REPORT/'national_data_coverage.md').write_text(text+'\n年度森林样本见 national_forest_sample_statistics.csv，逐区域、类型、年份和指标的有效观测基础见 regional_ecological_availability.csv。地理报告区是固定坐标分区，不声称复制母论文气候区。\n',encoding='utf-8')
        # Reports are frozen as artifacts too; volatile live status is excluded.
        patterns=['stage1c*','final*','national_data_coverage.md','national_forest_sample_statistics.csv','server_migration_report.md']
        reports=set()
        for pattern in patterns:reports.update(p for p in REPORT.glob(pattern) if p.is_file() and p.suffix in ['.md','.json','.xml','.csv'])
        excluded={'stage1c_artifact_manifest.json','stage1c_live_status.json','stage1c_recovery_live_status.json','stage1c_final_acceptance_progress.json'}
        reports=[p for p in sorted(reports) if p.name not in excluded]
        suspect=re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----|[?&](?:sig|access_token|refresh_token|token)=|"(?:access_token|refresh_token|client_secret)"\s*:\s*"',re.I)
        report_records=[]
        with tarfile.open(OUT/'frozen_reports.tar.gz','w:gz') as archive:
            for path in reports:
                if suspect.search(path.read_text(encoding='utf-8',errors='replace')):raise ValueError('Credential-like material in report; freeze refused')
                report_records.append({'path':str(path.relative_to(ROOT)),'sha256':hash_file(path),'bytes':path.stat().st_size})
                archive.add(path,arcname=str(path.relative_to(ROOT)))
        save_json(OUT/'frozen_report_inventory.json',{'reports':report_records,'credential_pattern_scan':'PASS'})
        metadata=[{'path':str(p.relative_to(ROOT)),'sha256':hash_file(p),'bytes':p.stat().st_size} for p in sorted(OUT.rglob('*'))
                  if p.is_file() and p.name not in ['dataset_version.json','dataset_checksums.json'] and p.suffix not in ['.lock','.tmp']]
        save_json(OUT/'dataset_checksums.json',{'status':'FINAL_HASH_INVENTORY_VERIFIED','algorithm':'SHA-256','file_inventory':'frozen_file_inventory.jsonl',
          'file_inventory_sha256':hash_file(OUT/'frozen_file_inventory.jsonl'),'metadata':metadata,'final_full_file_rehash_pending':False})
        version['dataset_checksums_sha256']=hash_file(OUT/'dataset_checksums.json')
        save_json(REPORT/'stage1c_live_status.json',version)
        # Final authority is committed last. Any earlier failure remains PARTIAL.
        save_json(OUT/'dataset_version.json',version)
        print('FINAL_DATASET_READY_FROZEN',stamp,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--check-only',action='store_true');parser.add_argument('--audit-published-ecology',action='store_true');parser.add_argument('--audit-completed-tables',action='store_true');args=parser.parse_args()
    if args.audit_published_ecology:audit_published_ecology()
    elif args.audit_completed_tables:
        from stage1c_freeze_guard import require_unfrozen
        require_unfrozen();grid=pd.read_parquet(OUT/'spatial_grid_registry.parquet');groups=pd.read_parquet(OUT/'forest_group_registry.parquet')
        audit_pentads(grid);print('PENTAD_FULL_KEYS_AND_SUPPORT_PASS',flush=True)
        forest_and_sif_keys(grid);print('FOREST_AND_SIF_KEYS_PASS',flush=True)
        print('COMPLETED_AUXILIARY_KEYS_AND_COVERAGE_PASS',audit_auxiliary(groups,include={'D6','D7','D9'}),flush=True)
    else:main(args.check_only)
