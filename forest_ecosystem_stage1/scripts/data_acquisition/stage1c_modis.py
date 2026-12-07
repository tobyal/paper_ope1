"""National D3/D4: deduplicated native blocks, strict QA, common-support moments.

Reuses Stage1B native readers/QA/periods. Checkpoints are per disjoint native
block and date; a final date is published only after every block is verified.
"""
import concurrent.futures,datetime as dt,hashlib,json,os,time,faulthandler,signal,multiprocessing
from collections import defaultdict
from pathlib import Path
import numpy as np,pandas as pd
from affine import Affine
from rasterio.windows import Window
import common
from common import ROOT,META,REPORT,hash_file,save_json,process_lock,safe_error
from forest_spatial_index import map_year
from stream_stac import discover_year
from stage1c_stream import read_item
from native_quality_control import evi,gpp,period,observation_doy,QC_SHA,QC_VERSION
from stage1c_native_support import BASE,STATE as WEIGHT_STATE,groups,build_plan,map_support,weights,identity
from stage1c_climate import budget

STATE=BASE/'quality_control/modis';PREFIXES=['evi','gpp','joint_evi','joint_gpp']
# Scientific formulas/QA/native support are unchanged by response cleanup and
# stable merge ordering. Preserve verified block identities with a separate,
# mandatory implementation compatibility receipt and both implementation hashes.
INITIAL_IMPLEMENTATION='8ede132ad645f3474fbfeafe214fd20014b07c515823347c3a395a28e56db1ec'
INITIAL_TRANSPORT='2a21e6ad683ce7f4e4f325d8c3f534dae77fc256a0457d59380596ac8b2a696c'

def moments(value,mask,w,group_ids,target,observed=None):
    position=np.searchsorted(group_ids,w.group_index.to_numpy());p=w.pixel_index.to_numpy(int);a=w.area_m2.to_numpy()
    valid=mask.ravel()[p];x=value.ravel()[p];n=len(group_ids)
    bincount=lambda x:np.bincount(position,weights=x,minlength=n)
    stats={'weight_sum':bincount(np.where(valid,a,0)),'weighted_sum':bincount(np.where(valid,a*x,0)),
           'weighted_sum_of_squares':bincount(np.where(valid,a*x*x,0)),
           'valid_pixel_count':bincount(valid.astype(int)).astype(np.int64),
           'qa_rejected_pixel_count':bincount((~valid).astype(int)).astype(np.int64),
           'source_supported_area_m2':bincount(a)}
    if observed is not None:
        d=observed.ravel()[p];lo=np.full(n,np.inf);hi=np.full(n,-np.inf)
        np.minimum.at(lo,position[valid],d[valid]);np.maximum.at(hi,position[valid],d[valid])
        stats.update(observation_doy_min=np.where(np.isfinite(lo),lo,np.nan),observation_doy_max=np.where(np.isfinite(hi),hi,np.nan),
                     observation_doy_weighted_sum=bincount(np.where(valid,a*d,0)))
    return stats

def source_by_tile(dataset,region,year):
    items=discover_year(dataset,region,year);selected={};versions={}
    for item in items:
        p=item['properties']
        if p.get('platform')!='terra':continue
        key=(p['start_datetime'][:10],int(p['modis:horizontal-tile']),int(p['modis:vertical-tile']))
        if key[0][:4]!=str(year):continue
        versions.setdefault('|'.join(map(str,key)),[]).append(item['id'])
        if key not in selected or item['id'].split('.')[-1]>selected[key]['id'].split('.')[-1]:selected[key]=item
    save_json(STATE/'catalog_reviews'/f'{dataset}_{year}.json',{'policy':'latest filename production timestamp within same product/tile/start date, independent of values',
              'alternative_versions':{k:v for k,v in versions.items() if len(v)>1},'selected_items':len(selected),
              'catalogue_complete':True,'catalogue_sha256':hash_file(META/'stac_continuous'/dataset/region['region_id']/f'{year}.json')})
    return selected

def process_block(job):
    block,date,items,fy,revision=job
    path=STATE/'block_checkpoints'/f'year={date[:4]}'/date/(block['block_id']+'.parquet');receipt=path.with_suffix('.json')
    sig=identity({'revision':revision,'block':block,'date':date,'forest_map_year':fy,'items':{k:v['id'] if v else None for k,v in items.items()}})
    if receipt.exists():
        p=json.loads(receipt.read_text())
        if p['identity']!=sig or not path.exists() or hash_file(path)!=p['sha256']:raise ValueError('MODIS block checkpoint identity changed')
        return path,p
    weight_path=WEIGHT_STATE/'weights'/f'forest_map_year={fy}'/(block['block_id']+'.parquet')
    weight_proof=json.loads(weight_path.with_suffix('.json').read_text())
    if hash_file(weight_path)!=weight_proof['sha256']:raise ValueError('Native weights changed')
    w=pd.read_parquet(weight_path);target=map_support(fy);ids=np.unique(w.group_index.to_numpy());n=len(ids)
    frame=pd.DataFrame({'group_index':ids});provenance=[];data={};periods={}
    for dataset in ['D3','D4']:
        item=items[dataset]
        if item is None or not n:
            data[dataset]=(np.full(block['shape'],np.nan),np.zeros(block['shape'],dtype=bool),None)
            continue
        raw,prov,af,crs=read_item(dataset,item,window=Window(*block['window']))
        if not np.allclose(list(af)[:6],block['affine'],rtol=0,atol=1e-6):raise ValueError('Source native block geometry changed')
        start,end,days=period(item);periods[dataset]={'start':str(start),'end':str(end),'days':days}
        values,valid,qa=evi(raw,start,end) if dataset=='D3' else gpp(raw)
        obs=observation_doy(raw['sur_refl_day_of_year'],start,end)[0] if dataset=='D3' else None
        excluded=0
        if dataset=='D3' and int(date[:4])==2020 and end.year>2020:
            cutoff=dt.date(2020,12,31).timetuple().tm_yday
            excluded=int((valid&(obs>cutoff)).sum());valid=valid&(obs<=cutoff)
        data[dataset]=(values,valid,obs)
        provenance.append({'dataset':dataset,'item':item['id'],'source_period':periods[dataset],'qa':qa,'assets':prov,
                           'post_2020_native_observations_excluded':excluded})
    ev,em,obs=data['D3'];gv,gm,_=data['D4']
    year=int(date[:4]);gpp_end=min(dt.date.fromisoformat(date)+dt.timedelta(days=7),dt.date(year,12,31))
    both=em&gm
    if obs is not None:both &= obs<=gpp_end.timetuple().tm_yday
    for prefix,value,valid,doy in [('evi',ev,em,obs),('gpp',gv,gm,None),('joint_evi',ev,both,obs),('joint_gpp',gv,both,None)]:
        if n:
            stats=moments(value,valid,w,ids,target,doy)
            for k,v in stats.items():frame[prefix+'_'+k]=v
    source_area=w.groupby('group_index').area_m2.sum().reindex(ids,fill_value=0).to_numpy()
    for dataset,prefix in [('D3','evi'),('D4','gpp')]:frame[prefix+'_source_present_area_m2']=source_area if items[dataset] is not None else 0.
    reference_checks=[]
    if date=='2003-01-01' and n:
        # Compare actual native values against the original Stage1B accumulator.
        # This gate limits validation work, never the national research domain.
        from aggregate_evi import aggregate
        check_ids=ids[:2];selected=target.iloc[check_ids]
        ww=w[w.group_index.isin(check_ids)].merge(selected[['group_index','grid_id','forest_type','forest_map_year']],on='group_index')
        tt=selected[['grid_id','forest_type','forest_map_year','target_area_m2']].to_dict('records')
        for prefix,value,valid in [('evi',ev,em),('gpp',gv,gm),('joint_evi',ev,both),('joint_gpp',gv,both)]:
            original=aggregate(value,valid,ww,tt,prefix)
            actual=frame.set_index('group_index').loc[check_ids]
            maximum=0.
            for c in ['weight_sum','weighted_sum','weighted_sum_of_squares']:
                delta=np.abs(original[c].to_numpy()-actual[prefix+'_'+c].to_numpy());maximum=max(maximum,float(delta.max()))
                if not np.allclose(original[c],actual[prefix+'_'+c],rtol=1e-12,atol=1e-4):raise ValueError('Native vectorized moments disagree with reference')
            reference_checks.append({'prefix':prefix,'groups':len(check_ids),'maximum_absolute_moment_difference':maximum})
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
    p={'identity':sig,'sha256':hash_file(path),'rows':n,'date':date,'forest_map_year':fy,'block_id':block['block_id'],
       'native_weight_sha256':weight_proof['sha256'],'sources':provenance,'source_catalogue_absent':[k for k,v in items.items() if v is None],
       'network_payload_bytes':sum(a['network_payload_bytes'] for s in provenance for a in s['assets']),
       'processing_complete':True,'date_merge_pending':True,'reference_accumulator_checks':reference_checks}
    save_json(receipt,p);return path,p

def combine(partitions,fy,date):
    target=map_support(fy).drop(columns='geometry');frames=[pd.read_parquet(p) for p in partitions]
    f=pd.concat([x for x in frames if len(x)],ignore_index=True)
    numeric=[c for c in f if c!='group_index'];rules={c:('min' if c.endswith('doy_min') else 'max' if c.endswith('doy_max') else 'sum') for c in numeric}
    merged=f.groupby('group_index',sort=True).agg(rules).reindex(target.group_index)
    for c in numeric:
        if not c.endswith(('doy_min','doy_max')):merged[c]=merged[c].fillna(0)
    result=target.reset_index(drop=True).join(merged.reset_index(drop=True))
    for prefix in PREFIXES:
        w=result[prefix+'_weight_sum'];sx=result[prefix+'_weighted_sum'];sx2=result[prefix+'_weighted_sum_of_squares'];area=result.target_area_m2
        if (w>area+1e-3).any():raise ValueError('Merged valid area exceeds forest target')
        if (result[prefix+'_source_supported_area_m2']>area+1e-2).any():raise ValueError('Duplicate source geometric support')
        mean=sx.div(w.where(w>0));result[prefix+'_weighted_mean']=mean
        result[prefix+'_weighted_std']=np.sqrt(np.maximum(0,sx2.div(w.where(w>0))-mean*mean))
        result[prefix+'_valid_area_m2']=w;result[prefix+'_valid_area_fraction']=w.div(area.where(area>0))
        result[prefix+'_sufficient_valid_forest_area']=(area>0)&(result[prefix+'_valid_area_fraction']>=.5)
        if prefix in ['evi','joint_evi']:
            result[prefix+'_observation_doy_mean']=result[prefix+'_observation_doy_weighted_sum'].div(w.where(w>0))
    if not np.allclose(result.joint_evi_valid_area_m2,result.joint_gpp_valid_area_m2,rtol=0,atol=1e-6):raise ValueError('Joint support diverged')
    if (result.joint_evi_valid_area_m2>result.evi_valid_area_m2+1e-3).any() or (result.joint_gpp_valid_area_m2>result.gpp_valid_area_m2+1e-3).any():raise ValueError('Joint support exceeds individual support')
    start=dt.date.fromisoformat(date);gend=min(start+dt.timedelta(days=7),dt.date(start.year,12,31));eend=start+dt.timedelta(days=7)
    result['date']=date;result['period_start']=date;result['evi_source_period_end']=str(eend);result['evi_source_period_days']=8
    result['evi_analysis_period_end']=str(min(eend,dt.date(2020,12,31)));result['gpp_period_end']=str(gend)
    result['gpp_period_days']=(gend-start).days+1;result['period_end']=str(gend);result['period_days']=result.gpp_period_days
    result['gpp_daily_mean']=result.gpp_weighted_mean/result.gpp_period_days;result['joint_gpp_daily_mean']=result.joint_gpp_weighted_mean/result.gpp_period_days
    result['gpp_units']='kg C m-2 per source composite';result['gpp_daily_mean_units']='kg C m-2 day-1; period rate, not independent daily observations'
    result['evi_units']='dimensionless';result['forest_map_age_years']=start.year-fy
    result['forest_identity_uncertainty']='strictly prior five-year 1 km CVP map; snapshot does not prove absence of within-interval conversion'
    result['source_period_crosses_calendar_year']=eend.year!=start.year
    result['source_period_crosses_forest_map_switch']=eend.year!=start.year and eend.year in [2006,2011,2016]
    result['qa_version']=QC_VERSION;result['processing_calendar_complete']=True
    result['evi_source_observation_present']=result.evi_source_present_area_m2>0;result['gpp_source_observation_present']=result.gpp_source_present_area_m2>0
    result['observation_status']=np.where(result.target_area_m2>0,'PROCESSED_ACTUAL_SOURCE_SUPPORT','TARGET_FOREST_AREA_ZERO')
    if result.duplicated(['grid_id','forest_type','date']).any():raise ValueError('Duplicate final scientific key')
    return result

def reuse_legacy_independent(frame,date):
    """Reuse compatible verified independent statistics; joint moments are extended.

    Native national blocks still need bytes shared with neighboring grids. Old
    independent group statistics are retained and checked against this extension.
    """
    year=int(date[:4]);checks=[]
    for folder,prefix in [('evi_8day','evi'),('gpp_8day','gpp')]:
        if prefix=='evi' and date=='2020-12-26':continue  # Explicit no-2021 support refinement.
        old=pd.concat([pd.read_parquet(p,filters=[('date','==',date)]) for p in (ROOT/'data/processed/stage1b'/folder/f'year={year}').glob('*.parquet')],ignore_index=True)
        old=old.set_index(['grid_id','forest_type']);indexed=frame.set_index(['grid_id','forest_type']);keys=indexed.index.intersection(old.index)
        # Source geometry and masks are unchanged; values must agree before reuse.
        for c in [prefix+'_weighted_mean',prefix+'_weighted_std',prefix+'_valid_area_m2']:
            if not np.allclose(indexed.loc[keys,c],old.loc[keys,c],rtol=1e-8,atol=1e-7,equal_nan=True):
                checks.append({'product':prefix,'status':'SOURCE_OR_SUPPORT_DIFFERENCE_RETAINED_NEW_REVISION','field':c,'groups':len(keys)});break
        else:
            mapping={prefix+'_weighted_mean':prefix+'_weighted_mean',prefix+'_weighted_std':prefix+'_weighted_std',
              prefix+'_weight_sum':'weight_sum',prefix+'_weighted_sum':'weighted_sum',prefix+'_weighted_sum_of_squares':'weighted_sum_of_squares',
              prefix+'_valid_area_m2':prefix+'_valid_area_m2',prefix+'_valid_pixel_count':prefix+'_valid_pixel_count'}
            for target,source in mapping.items():indexed.loc[keys,target]=old.loc[keys,source]
            indexed.loc[keys,prefix+'_reused_stage1b_processing_id']=old.loc[keys,'processing_id']
            frame=indexed.reset_index();checks.append({'product':prefix,'status':'VERIFIED_STATISTICS_REUSED','groups':len(keys)})
    return frame,checks

def audit_weight_coverage(plan):
    results=[]
    for year in [1995,2000,2005,2010,2015]:
        target=map_support(year);summed=np.zeros(len(target))
        for block in plan['blocks']:
            path=WEIGHT_STATE/'weights'/f'forest_map_year={year}'/(block['block_id']+'.parquet')
            proof=json.loads(path.with_suffix('.json').read_text())
            if hash_file(path)!=proof['sha256']:raise ValueError('Changed national weights')
            w=pd.read_parquet(path,columns=['group_index','area_m2'])
            summed+=np.bincount(w.group_index.to_numpy(),weights=w.area_m2.to_numpy(),minlength=len(target))
        delta=np.abs(summed-target.target_area_m2.to_numpy());maximum=float(delta.max())
        if maximum>.01:raise ValueError('National block coverage does not conserve CVP forest area')
        results.append({'forest_map_year':year,'forest_groups':len(target),'maximum_absolute_area_error_m2':maximum})
    save_json(REPORT/'stage1c_national_native_area_conservation.json',{'status':'PASS','maps':results,'atol_m2':.01})

def worker_session():
    # Do not share parent HTTP connections or native GDAL driver state between
    # concurrent blocks. Per-block asset reads retain the validated reader.
    import requests
    common.HTTP_SESSION=requests.Session();common.HTTP_SESSION.trust_env=False
    adapter=requests.adapters.HTTPAdapter(pool_connections=8,pool_maxsize=8,pool_block=True)
    common.HTTP_SESSION.mount('https://',adapter);common.HTTP_SESSION.mount('http://',adapter)
    faulthandler.register(signal.SIGUSR1,all_threads=True)

def process_tile(tile_jobs):
    """Reuse one native COG handle per asset; scientific block function unchanged."""
    global read_item
    from stage1c_blockset_reader import read_blockset
    result=[];pending=[]
    for job in tile_jobs:
        block,date,items,fy,revision=job
        receipt=STATE/'block_checkpoints'/f'year={date[:4]}'/date/(block['block_id']+'.json')
        if receipt.exists():result.append(process_block(job))
        else:pending.append(job)
    if not pending:return result
    native=[]
    for b,date,items,fy,revision in pending:
        p=WEIGHT_STATE/'weights'/f'forest_map_year={fy}'/(b['block_id']+'.json')
        if json.loads(p.read_text())['rows']>0:native.append(b)
    cache={};items=pending[0][2]
    for dataset in ['D3','D4']:
        if items[dataset] is None:continue
        data=read_blockset(dataset,items[dataset],native)
        for b in native:cache[(dataset,items[dataset]['id'],tuple(b['window']))]=data[b['block_id']]
    original=read_item
    def cached_reader(dataset,item,bbox=None,window=None,force_remote=False):
        if window is None:raise ValueError('Native block window is required')
        return cache[(dataset,item['id'],tuple(window.flatten()))]
    read_item=cached_reader
    try:
        for job in pending:
            result.append(process_block(job));print('NATIVE_TILE_BLOCK_VERIFIED',job[1],job[0]['block_id'],flush=True)
    finally:read_item=original
    return result

def main():
    if os.name=='nt':raise RuntimeError('National processing runs on the server')
    faulthandler.register(signal.SIGUSR1,all_threads=True)
    common.CFG['http_proxy']=None;common.CFG['minimum_request_interval_seconds']=.05;common.HTTP_SESSION.trust_env=False
    STATE.mkdir(parents=True,exist_ok=True)
    with process_lock(STATE/'.writer.lock',timeout=1):
        for name in ['stage1c_cross_tile_gate.json','stage1c_native_weight_equivalence.json']:
            if json.loads((REPORT/name).read_text())['status']!='PASS':raise ValueError('Engineering gate has not passed')
        if not (REPORT/'stage1c_gpp_source_investigation.json').exists():raise ValueError('2014 GPP investigation missing')
        while not (WEIGHT_STATE/'weights_complete.json').exists():
            print('WAITING_FOR_VERIFIED_NATIVE_WEIGHTS',flush=True);time.sleep(30)
        plan=build_plan();registry=groups();audit_weight_coverage(plan);region={'region_id':'national_frozen_stage1c','bbox':plan['bbox']}
        compatibility=json.loads((STATE/'implementation_compatibility.json').read_text())
        blockset=json.loads((REPORT/'stage1c_blockset_reader_gate.json').read_text())
        if blockset['status']!='PASS' or blockset['reader_sha256']!=hash_file(ROOT/'scripts/data_acquisition/stage1c_blockset_reader.py'):raise ValueError('Native block-set reader gate missing')
        implementation={'driver':hash_file(__file__),'transport':hash_file(ROOT/'scripts/data_acquisition/stage1c_stream.py'),
            'bridge':hash_file(ROOT/'scripts/data_acquisition/stage1c_process_bridge.py'),
            'bridge_worker':hash_file(ROOT/'scripts/data_acquisition/stage1c_http_bridge_worker.py')}
        if compatibility['status']!='PASS' or compatibility['implementation']!=implementation:raise ValueError('Implementation equivalence has not been verified')
        revision=identity({'implementation':INITIAL_IMPLEMENTATION,'native_support':hash_file(ROOT/'scripts/data_acquisition/stage1c_native_support.py'),
                          'stream':INITIAL_TRANSPORT,'qa':QC_SHA,'groups':hash_file(META/'final_dataset_v1/forest_group_registry.parquet')})
        save_json(STATE/'national_plan.json',{'groups':len(registry),'expected_composites_per_group':828,'expected_rows':len(registry)*828,
                   'native_blocks_per_date':len(plan['blocks']),'maximum_concurrent_native_blocks':2,'scientific_revision':revision})
        for year in range(2003,2021):
            if year==2014:
                save_json(STATE/'pending_source_repair_2014.json',{'status':'NOT_YET_PROCESSED','reason':'Same-version GEE/PC differences require explicit source repair; unprocessed is not natural missing.','qa_unchanged':True})
                continue
            fy=map_year(year);target=map_support(fy)
            catalogs={d:source_by_tile(d,region,year) for d in ['D3','D4']}
            dates=[str(dt.date(year,1,1)+dt.timedelta(days=d)) for d in range(0,(dt.date(year+1,1,1)-dt.date(year,1,1)).days,8)]
            for date in dates:
                path=BASE/'ecological_timeseries'/f'year={year}'/(date+'.parquet');proof=STATE/'date_receipts'/(date+'.json')
                if proof.exists():
                    prior=json.loads(proof.read_text())
                    if prior['revision']!=revision or hash_file(path)!=prior['sha256']:raise ValueError('Final MODIS date changed')
                    continue
                budget();jobs=[(b,date,{d:catalogs[d].get((date,b['h'],b['v'])) for d in catalogs},fy,revision) for b in plan['blocks']]
                results=[];errors=[]
                tile_jobs=defaultdict(list)
                for job in jobs:tile_jobs[(job[0]['h'],job[0]['v'])].append(job)
                with concurrent.futures.ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('fork'),initializer=worker_session) as pool:
                    futures={pool.submit(process_tile,j):str(tile) for tile,j in tile_jobs.items()}
                    for future in concurrent.futures.as_completed(futures):
                        block=futures[future]
                        try:results.extend(future.result())
                        except Exception as exc:
                            errors.append({'block':block,'error':safe_error(exc),'type':type(exc).__name__})
                        save_json(STATE/'progress.json',{'date':date,'verified_blocks':len(results),'expected_blocks':len(jobs),'errors':errors,'status':'RUNNING'})
                if errors:
                    save_json(STATE/'failures'/(date+'.json'),{'date':date,'blocks':errors,'unprocessed_is_not_natural_missing':True})
                    raise RuntimeError('Native block failures; completed blocks retained, affected date not published')
                results.sort(key=lambda x:x[1]['block_id'])
                frame=combine([p for p,_ in results],fy,date);frame,reused=reuse_legacy_independent(frame,date)
                # Recompute dependent fields after compatible legacy statistics
                # are reused so stored rates/fractions have exactly one source.
                for prefix in ['evi','gpp']:
                    frame[prefix+'_valid_area_fraction']=frame[prefix+'_valid_area_m2'].div(frame.target_area_m2.where(frame.target_area_m2>0))
                    frame[prefix+'_sufficient_valid_forest_area']=(frame.target_area_m2>0)&(frame[prefix+'_valid_area_fraction']>=.5)
                frame['gpp_daily_mean']=frame.gpp_weighted_mean/frame.gpp_period_days
                if len(frame)!=len(registry):raise ValueError('Incomplete forest group calendar')
                path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
                save_json(proof,{'date':date,'revision':revision,'implementation':implementation,'rows':len(frame),'sha256':hash_file(path),'processing_calendar_complete':True,
                    'blocks':[{'block_id':p['block_id'],'identity':p['identity'],'sha256':p['sha256']} for _,p in sorted(results,key=lambda x:x[1]['block_id'])],
                    'network_payload_bytes':sum(p['network_payload_bytes'] for _,p in results),'legacy_reuse':reused})
                print('NATIONAL_MODIS_DATE_VERIFIED',date,len(frame),'rows',flush=True)
        completed=len(list((STATE/'date_receipts').glob('*.json')))
        if completed==828:save_json(STATE/'completion.json',{'status':'PROCESSING_COMPLETE_PENDING_NATIONAL_QA','expected_rows':len(registry)*828})
        else:save_json(STATE/'incomplete_calendar.json',{'status':'PARTIAL','published_dates':completed,'expected_dates':828,'source_repair_pending_years':[2014]})

if __name__=='__main__':main()
