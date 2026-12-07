"""Incremental real-file QA, per-grid calendar coverage, and explicit missing states."""
import datetime as dt,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import numpy as np,pandas as pd,pyarrow.parquet as pq,yaml
from common import ROOT,META,REPORT,hash_file,save_json
from stage1c_native_support import BASE
from stage1c_climate import BANDS,DERIVED,derive
from forest_spatial_index import map_year

OUT=META/'final_dataset_v1';STATE=BASE/'quality_control/national_audit'
AUDIT_REVISION=hash_file(__file__)

def write_parquet(path,frame):path.parent.mkdir(parents=True,exist_ok=True);frame.to_parquet(path,index=False,compression='zstd')

def audit_partition(path,table,grid_ids):
    ident=hash_file(path);proof=STATE/'partitions'/AUDIT_REVISION/(ident+'.json')
    if proof.exists():return json.loads(proof.read_text())
    f=pd.read_parquet(path);keys=['grid_id']
    if 'forest_type' in f:keys.append('forest_type')
    keys+=['date'] if 'date' in f else ['forest_map_year']
    duplicate=int(f.duplicated(keys).sum())
    outside=int((~f.grid_id.isin(grid_ids)).sum())
    if duplicate:raise ValueError('Duplicate scientific keys in '+str(path))
    if outside and table!='forest_grid_attributes':raise ValueError('Foreign grid identifier in '+str(path))
    if 'date' in f and 'forest_map_year' in f and table!='sif_validation':
        years=pd.to_datetime(f.date).dt.year;expected=years.map(map_year)
        if not f.forest_map_year.eq(expected).all():raise ValueError('Historical forest identity mismatch')
    checks={};missing={}
    if table=='climate_daily':
        expected=derive(f[['grid_id','date']+BANDS])
        if not f.source_values_complete.eq(expected.source_values_complete).all():raise ValueError('Climate source-completeness flag disagrees with original fields')
        for col in DERIVED:
            if not np.allclose(f[col],expected[col],rtol=1e-12,atol=1e-10,equal_nan=True):raise ValueError('Derived climate variable inconsistent: '+col)
        checks['all_source_variables_present_rows']=int(f[BANDS].notna().all(axis=1).sum())
        checks['negative_precipitation_rows_retained']=int((f.total_precipitation_sum<0).sum())
        checks['negative_VPD_rows_retained']=int((f.vpd_kpa<0).sum())
        checks['soil_moisture_outside_0_1_rows_retained']=int(((f[[c for c in BANDS if c.startswith('volumetric')]]<0)|(f[[c for c in BANDS if c.startswith('volumetric')]]>1)).any(axis=1).sum())
        missing={col:int(f[col].isna().sum()) for col in BANDS+DERIVED}
    if 'target_area_m2' in f:
        area=f.target_area_m2.to_numpy(float);tolerance=np.maximum(1.,area*1e-6)
        for col in f:
            if (col.endswith(('valid_area_m2','observed_area_m2','supported_area_m2')) or col in ['classified_valid_area_m2','valid_land_area_m2']) and 'unknown' not in col and 'unobserved' not in col:
                values=f[col].to_numpy(float)
                if np.any(values<-.001) or np.any(values>area+tolerance):raise ValueError('Area relationship violated: '+col)
        for prefix in ['evi','gpp','joint_evi','joint_gpp']:
            value=prefix+'_weighted_mean';support=prefix+'_valid_area_m2'
            if value in f:
                if not f.loc[f[support]<=0,value].isna().all():raise ValueError('Missing ecological support filled with a value')
                checks[prefix+'_source_observed_rows']=int(f.get(prefix+'_source_observation_present',pd.Series(False,index=f.index)).sum()) if prefix in ['evi','gpp'] else None
                checks[prefix+'_QA_valid_rows']=int((f[support]>0).sum());checks[prefix+'_sufficient_area_rows']=int(f[prefix+'_sufficient_valid_forest_area'].sum())
    if 'burned_area_m2' in f:
        if (f.burned_area_sum_m2>f.valid_observed_area_m2+.001).any():raise ValueError('Burned area exceeds observed area')
        if not f.loc[f.valid_observed_area_m2==0,'burned_area_m2'].isna().all():raise ValueError('Missing fire observations treated as no burn')
        checks['fire_observed_rows']=int((f.valid_observed_area_m2>0).sum())
        checks['fire_unobserved_rows']=int((f.valid_observed_area_m2==0).sum())
    if table=='sif_validation':
        if f.forest_specific_observation.any():raise ValueError('Coarse SIF incorrectly split by forest type')
        checks['sif_QA_valid_rows']=int((f.sif_dc_valid_area_m2>0).sum())
        checks['source_end_unresolved_rows']=int(f.year_end_source_bound_not_explicit.sum())
        checks['strict_no_future_support_eligible_rows']=int(f.eligible_within_2020_without_future_support_assumption.sum())
    record={'status':'PASS','audit_revision':AUDIT_REVISION,'table':table,'path':str(path.relative_to(ROOT)),'sha256':ident,'rows':len(f),'keys':keys,
      'duplicate_keys':duplicate,'excluded_candidate_rows_outside_selected_domain':outside if table=='forest_grid_attributes' else 0,
      'logical_selected_rows':len(f)-outside,'checks':checks,'missing_fields':missing}
    save_json(proof,record);return record

def climate_coverage(grid):
    index=pd.Index(grid.grid_id);parts=[]
    for year in range(1981,2021):
        days=(dt.date(year+1,1,1)-dt.date(year,1,1)).days;n=len(index);counts=np.zeros((n,days),dtype=np.uint8);valid=np.zeros((n,days),dtype=bool)
        paths=sorted((BASE/'climate_daily'/f'year={year}').rglob('*.parquet'))
        for path in paths:
            for batch in pq.ParquetFile(path).iter_batches(columns=['grid_id','date','source_values_complete'],batch_size=250000):
                f=batch.to_pandas();r=index.get_indexer(f.grid_id);dates=pd.to_datetime(f.date)
                if not dates.dt.year.eq(year).all():raise ValueError('Climate dates disagree with the year partition')
                c=dates.dt.dayofyear.to_numpy()-1
                if (r<0).any() or (c>=days).any():raise ValueError('Climate calendar/grid foreign key mismatch')
                np.add.at(counts,(r,c),1);valid[r,c]=f.source_values_complete
        if (counts>1).any():raise ValueError('Climate scientific key duplicated across partitions')
        result=pd.DataFrame({'grid_id':index,'year':year,'expected_days':days,'processed_days':counts.sum(axis=1),
          'source_complete_days':valid.sum(axis=1),'unprocessed_days':(counts==0).sum(axis=1),
          'processed_source_missing_days':((counts>0)&~valid).sum(axis=1)})
        write_parquet(OUT/'grid_coverage/climate'/f'{year}.parquet',result)
        parts.append({'dataset':'D2','year':year,'expected_observations':n*days,'processed_observations':int(counts.sum()),
          'unprocessed_observations':int((counts==0).sum()),'processed_source_missing_observations':int(((counts>0)&~valid).sum()),'QA_or_area_insufficient_observations':None})
    return parts

def ecological_coverage(groups):
    # Complete expected calendar is present in the audit even before processing.
    dates=[str(dt.date(year,1,1)+dt.timedelta(days=d)) for year in range(2003,2021) for d in range(0,(dt.date(year+1,1,1)-dt.date(year,1,1)).days,8)]
    n=len(groups);states={p:np.full((n,len(dates)),-1,dtype=np.int8) for p in ['evi','gpp','joint']};eligible=np.zeros((n,len(dates)),dtype=bool)
    for di,date in enumerate(dates):
        path=BASE/'ecological_timeseries'/f'year={date[:4]}'/(date+'.parquet')
        if not path.exists():continue
        f=pd.read_parquet(path).set_index('group_index').reindex(range(n))
        if len(f)!=n or f.grid_id.isna().any():raise ValueError('Ecological group calendar incomplete')
        if not np.array_equal(f.grid_id,groups.grid_id) or not np.array_equal(f.forest_type,groups.forest_type):raise ValueError('Ecological group foreign keys disagree')
        eligible[:,di]=f.eligible_at_map_year.to_numpy(bool)
        for prefix in states:
            col='joint_evi' if prefix=='joint' else prefix
            source=(f.evi_source_observation_present&f.gpp_source_observation_present) if prefix=='joint' else f[prefix+'_source_observation_present']
            valid=f[col+'_valid_area_m2']>0;sufficient=f[col+'_sufficient_valid_forest_area']
            states[prefix][:,di]=np.select([sufficient,valid,source],[3,2,1],default=0).astype(np.int8)
    results=[];distributions=[]
    for prefix,matrix in states.items():
        for year in range(2003,2021):
            cols=[i for i,d in enumerate(dates) if d.startswith(str(year))];m=matrix[:,cols];el=eligible[:,cols]
            record=groups[['grid_id','forest_type','group_index']].copy();record['year']=year
            record['processed_periods']=(m>=0).sum(axis=1);record['unprocessed_periods']=(m<0).sum(axis=1)
            record['source_absent_periods']=(m==0).sum(axis=1);record['source_present_QA_rejected_periods']=(m==1).sum(axis=1)
            record['QA_valid_below_half_area_periods']=(m==2).sum(axis=1);record['sufficient_area_periods']=(m==3).sum(axis=1)
            record['eligible_processed_periods']=((m>=0)&el).sum(axis=1);record['eligible_sufficient_area_periods']=((m==3)&el).sum(axis=1)
            run=np.zeros(n,dtype=np.int16);maximum=run.copy()
            for col in range(len(cols)):
                run=np.where((m[:,col]>=0)&(m[:,col]<=1)&el[:,col],run+1,0);maximum=np.maximum(maximum,run)
            record['max_contiguous_processed_missing_periods_within_year']=maximum
            write_parquet(OUT/'grid_coverage'/prefix/f'{year}.parquet',record)
            results.append({'dataset':prefix,'year':year,'expected_observations':n*46,'processed_observations':int((m>=0).sum()),
              'unprocessed_observations':int((m<0).sum()),'processed_source_missing_observations':int((m==0).sum()),
              'QA_or_area_insufficient_observations':int(((m==1)|(m==2)).sum())})
        # Actual acquisition calendar continues across Dec/Jan. Unprocessed or
        # ineligible periods break runs; neither is labelled natural missing.
        period_days=np.array([(min(dt.date.fromisoformat(d)+dt.timedelta(days=7),dt.date(int(d[:4]),12,31))-dt.date.fromisoformat(d)).days+1 for d in dates])
        for definition,mask in [('source_or_QA_missing',(matrix>=0)&(matrix<=1)&eligible),
                                ('below_half_valid_area',(matrix>=0)&(matrix<3)&eligible)]:
            maximum,maximum_days,hist=continuous_runs(mask,period_days,groups.forest_type.to_numpy())
            frame=groups[['grid_id','forest_type','group_index']].copy();frame['maximum_contiguous_processed_periods']=maximum
            frame['maximum_contiguous_acquisition_calendar_days']=maximum_days;frame['definition']=definition
            frame['unprocessed_periods_break_runs']=True;frame['forest_identity_ineligible_periods_break_runs']=True
            write_parquet(OUT/'grid_coverage'/prefix/('full_calendar_'+definition+'.parquet'),frame)
            distributions.extend({'dataset':prefix,'definition':definition,**r} for r in hist)
    pd.DataFrame(distributions,columns=['dataset','definition','forest_type','run_length_periods','run_count']).to_csv(OUT/'ecological_missing_run_distribution.csv',index=False)
    return results

def continuous_runs(mask,period_days,forest_types):
    n,width=mask.shape;run=np.zeros(n,dtype=np.int16);days=np.zeros(n,dtype=np.int32)
    maximum=run.copy();maximum_days=days.copy();hist={};type_masks={kind:forest_types==kind for kind in np.unique(forest_types)}
    for column in range(width+1):
        current=mask[:,column] if column<width else np.zeros(n,dtype=bool)
        ended=(run>0)&~current
        for kind,type_mask in type_masks.items():
            values,counts=np.unique(run[ended&type_mask],return_counts=True)
            for value,count in zip(values,counts):hist[(kind,int(value))]=hist.get((kind,int(value)),0)+int(count)
        run=np.where(current,run+1,0);days=np.where(current,days+(period_days[column] if column<width else 0),0)
        maximum=np.maximum(maximum,run);maximum_days=np.maximum(maximum_days,days)
    return maximum,maximum_days,[{'forest_type':kind,'run_length_periods':length,'run_count':count} for (kind,length),count in sorted(hist.items())]

def main():
    from stage1c_freeze_guard import require_unfrozen
    require_unfrozen()
    STATE.mkdir(parents=True,exist_ok=True);grid=pd.read_parquet(OUT/'spatial_grid_registry.parquet');ids=set(grid.grid_id)
    groups=pd.read_parquet(OUT/'forest_group_registry.parquet');rows=[]
    tables=['forest_grid_attributes','climate_daily','hydrology_pentad','ecological_timeseries','forest_annual_attributes','disturbance_history','sif_validation']
    for table in tables:
        for path in sorted((BASE/table).rglob('*.parquet')):rows.append(audit_partition(path,table,ids))
        print('NATIONAL_QA_PARTITIONS_VERIFIED',table,sum(r['table']==table for r in rows),flush=True)
    quality=[]
    for table in tables:
        relevant=[r for r in rows if r['table']==table]
        quality.append({'table':table,'verified_partitions':len(relevant),'published_physical_rows':sum(r['rows'] for r in relevant),
          'selected_domain_logical_rows':sum(r['logical_selected_rows'] for r in relevant),'duplicate_keys_within_partitions':sum(r['duplicate_keys'] for r in relevant),
          'status':'PARTIAL_PROCESSING_ONGOING' if table not in ['forest_grid_attributes','sif_validation'] else 'CALENDAR_PROCESSED_PENDING_FINAL_ACCEPTANCE'})
    pd.DataFrame(quality).to_csv(OUT/'data_quality_summary.csv',index=False)
    missing=climate_coverage(grid)+ecological_coverage(groups);pd.DataFrame(missing).to_csv(OUT/'missing_observations.csv',index=False)
    save_json(STATE/'last_audit.json',{'status':'PASS_FOR_PUBLISHED_PARTITIONS_ONLY','snapshot_utc':dt.datetime.now(dt.timezone.utc).isoformat(),
       'audit_revision':AUDIT_REVISION,'partition_count':len(rows),'partition_proof_directory':str((STATE/'partitions'/AUDIT_REVISION).relative_to(ROOT)),
       'final_calendar_complete':False,'final_readiness_not_inferred':True,'climate_cross_partition_primary_keys_verified':True,'ecological_missing_run_scope':'Within-year and full-calendar runs, including year transitions; processed and eligible periods only; unprocessed periods break runs'})
    (REPORT/'final_data_quality_report.md').write_text('# 全国数据质量审计\n\n**已发布分区检查通过；全国处理尚未完成，不能据此宣布 READY。**\n\n'+pd.DataFrame(quality).to_string(index=False)+
       '\n\n逐网格、逐年份审计保存在 `data/metadata/final_dataset_v1/grid_coverage/`。`missing_observations.csv` 分开统计未处理、源缺失和 QA／面积不足。连续缺测同时报告年度内和跨年度长度及分布，只计已处理且森林身份符合条件的时段；未处理或身份不符会中断长度，不能充当自然缺测。日数为不重叠获取日历的跨度，不是对 MODIS 年末源支持的插值。\n\n生态源存在字段表示实际源影像目录/足迹可用，不能等同于像元已经通过 QA；填充值、范围和质量位拒绝原因保存在原生块来源证据中。源存在、QA 有效及达到面积阈值单独报告。\n\n候选森林属性保留所有排除记录；正式逻辑读取接口仅返回冻结获取网格，候选排除记录不进入科学关联。默认接口拒绝读取未冻结版本用于科学实验。\n',encoding='utf-8')
    print('NATIONAL_INCREMENTAL_QA_PASS',len(rows),flush=True)

if __name__=='__main__':main()
