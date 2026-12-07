"""National D6 annual categorical areas and D8 monthly fire areas on native supports."""
import argparse,calendar,concurrent.futures,datetime as dt,hashlib,json,os,time
import ee,numpy as np,pandas as pd
from affine import Affine
from rasterio.io import MemoryFile
from rasterio.windows import Window
import common
from common import ROOT,META,REPORT,hash_file,save_json,process_lock,safe_error
from forest_spatial_index import map_year
from stream_stac import discover_year
from stage1c_stream import read_item
from stage1c_native_support import BASE,STATE as WEIGHT_STATE,build_plan,map_support,identity
from stage1c_auxiliary_support import plan_for
from stage1c_climate import budget
from server_gee import initialize

def block_weights(block,fy):
    path=WEIGHT_STATE/'weights'/f'forest_map_year={fy}'/(block['block_id']+'.parquet')
    proof=json.loads(path.with_suffix('.json').read_text())
    if hash_file(path)!=proof['sha256']:raise ValueError('Native weight checksum mismatch')
    w=pd.read_parquet(path);ids=np.unique(w.group_index.to_numpy());pos=np.searchsorted(ids,w.group_index.to_numpy())
    return w,ids,pos,proof

def burn_stats(raw,w,ids,pos,date):
    n=len(ids);p=w.pixel_index.to_numpy(int);area=w.area_m2.to_numpy();day=raw['Burn_Date'];qa=raw['QA']
    start=dt.date.fromisoformat(date);end=dt.date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])
    valid=(day>=0)&(day<=(366 if calendar.isleap(start.year) else 365))&((qa&1)==1)&((qa&2)==2)&((qa&4)==0)&((qa>>5)==0)
    valid &= (day==0)|((day>=start.timetuple().tm_yday)&(day<=end.timetuple().tm_yday))
    good=valid.ravel()[p];days=day.ravel()[p];burn=good&(days>0)
    count=lambda value:np.bincount(pos,weights=value,minlength=n)
    low=np.full(n,np.inf);high=np.full(n,-np.inf);np.minimum.at(low,pos[burn],days[burn]);np.maximum.at(high,pos[burn],days[burn])
    return pd.DataFrame({'group_index':ids,'source_supported_area_m2':count(area),'valid_observed_area_m2':count(np.where(good,area,0)),
       'burned_area_sum_m2':count(np.where(burn,area,0)),'valid_pixel_count':count(good.astype(int)).astype(np.int64),
       'qa_rejected_pixel_count':count((~good).astype(int)).astype(np.int64),
       'burn_doy_min':np.where(np.isfinite(low),low,np.nan),'burn_doy_max':np.where(np.isfinite(high),high,np.nan),
       'burn_doy_area_weighted_sum':count(np.where(burn,area*days,0))})

def categorical_stats(lc,qc,w,ids,pos):
    p=w.pixel_index.to_numpy(int);a=w.area_m2.to_numpy();n=len(ids);classes=lc.ravel()[p]
    valid=(lc>=1)&(lc<=17)&(qc<=9)&~np.isin(qc,[1,3]);good=valid.ravel()[p]
    count=lambda value:np.bincount(pos,weights=value,minlength=n)
    f=pd.DataFrame({'group_index':ids,'source_supported_area_m2':count(a),'classified_valid_area_m2':count(np.where(good,a,0)),
                    'valid_pixel_count':count(good.astype(int)).astype(np.int64)})
    for code in range(1,18):f[f'lc_{code}_area_m2']=count(np.where(good&(classes==code),a,0))
    return f

def one_burn(job):
    block,date,item,fy,revision=job;state=BASE/'quality_control/D8';path=state/'blocks'/date/(block['block_id']+'.parquet');proof=path.with_suffix('.json')
    sig=identity({'block':block,'date':date,'source':item['id'] if item else None,'fy':fy,'revision':revision})
    if proof.exists():
        p=json.loads(proof.read_text())
        if p['identity']!=sig or hash_file(path)!=p['sha256']:raise ValueError('Fire checkpoint changed')
        return path,p
    w,ids,pos,weight=block_weights(block,fy);provenance=[]
    if item and len(w):
        raw,provenance,af,crs=read_item('D8',item,window=Window(*block['window']))
        if not np.allclose(list(af)[:6],block['affine'],rtol=0,atol=1e-6):raise ValueError('Native fire grid changed')
    else:raw={'Burn_Date':np.full(block['shape'],32767),'QA':np.full(block['shape'],255)}
    f=burn_stats(raw,w,ids,pos,date);f['source_present_area_m2']=f.source_supported_area_m2 if item else 0.
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.parquet.part');f.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
    p={'identity':sig,'sha256':hash_file(path),'source_item':item['id'] if item else None,'source_catalogue_absent':item is None,
       'native_weight_sha256':weight['sha256'],'assets':provenance,'network_payload_bytes':sum(a['network_payload_bytes'] for a in provenance)}
    save_json(proof,p);return path,p

def one_landcover(block,year,image,fy,revision,pre):
    state=BASE/'quality_control/D6';path=state/'blocks'/str(year)/(block['block_id']+'.parquet');proof=path.with_suffix('.json')
    sig=identity({'block':block,'year':year,'fy':fy,'revision':revision})
    if proof.exists():
        p=json.loads(proof.read_text())
        if p['identity']!=sig or hash_file(path)!=p['sha256']:raise ValueError('Landcover checkpoint changed')
        return path,p
    w,ids,pos,weight=block_weights(block,fy);payload=b''
    af=Affine(*pre['transform'])*Affine.translation(block['h']*2400+block['window'][0],block['v']*2400+block['window'][1])
    if not np.allclose(list(af)[:6],block['affine'],rtol=0,atol=1e-7):raise ValueError('GEE/COG native geometry differs')
    if len(w):
        url=image.getDownloadURL({'name':f'landcover_{year}_{block["block_id"]}','crs':pre['crs'],'crs_transform':list(af)[:6],
             'dimensions':[block['shape'][1],block['shape'][0]],'format':'GEO_TIFF'})
        response=common.request('GET',url);response.raise_for_status();payload=response.content
        with MemoryFile(payload) as mem:
            with mem.open() as src:
                if src.count!=2 or list(src.shape)!=block['shape'] or not np.allclose(list(src.transform)[:6],list(af)[:6],rtol=0,atol=1e-7):raise ValueError('Native landcover export changed')
                lc,qc=src.read()
    else:lc=np.full(block['shape'],65535);qc=lc.copy()
    f=categorical_stats(lc,qc,w,ids,pos);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.parquet.part')
    f.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
    p={'identity':sig,'sha256':hash_file(path),'collection':'MODIS/061/MCD12Q1','source_year':year,'source_bands':['LC_Type1','QC'],
       'native_affine':list(af)[:6],'native_crs':pre['crs'],'native_weight_sha256':weight['sha256'],
       'export_sha256':hashlib.sha256(payload).hexdigest() if payload else None,'network_payload_bytes':len(payload),
       'qc_histogram':{str(k):int(v) for k,v in zip(*np.unique(qc,return_counts=True))},
       'qa_definition':'class 1..17 and QC<=9 excluding 1,3; retains official backfill/relabel caveat','actual_eecu':'UNKNOWN'}
    save_json(proof,p);return path,p

def combine(paths,dataset,year,date):
    fy=map_year(year);target=map_support(fy).drop(columns='geometry')
    frames=[pd.read_parquet(p) for p in paths];f=pd.concat([x for x in frames if len(x)],ignore_index=True)
    rules={c:('min' if c=='burn_doy_min' else 'max' if c=='burn_doy_max' else 'sum') for c in f if c!='group_index'}
    combined=f.groupby('group_index',sort=True).agg(rules).reindex(target.group_index)
    for c in combined:
        if c not in ['burn_doy_min','burn_doy_max']:combined[c]=combined[c].fillna(0)
    result=target.reset_index(drop=True).join(combined.reset_index(drop=True));area=result.target_area_m2
    if (result.source_supported_area_m2>area+.01).any():raise ValueError('Overlapping auxiliary source geometry')
    if dataset=='D8':
        valid=result.valid_observed_area_m2;burn=result.burned_area_sum_m2
        if (burn>valid+1e-4).any() or (valid>area+1e-3).any():raise ValueError('Invalid burned/observed/target relationship')
        result['burned_area_m2']=burn.where(valid>0);result['burned_fraction']=burn.div(valid.where(valid>0))
        result['unobserved_area_m2']=(area-valid).clip(lower=0);result['valid_observed_fraction']=valid.div(area.where(area>0))
        result['burn_doy_mean']=result.burn_doy_area_weighted_sum.div(burn.where(burn>0))
        result['period_end']=str(dt.date(year,int(date[5:7]),calendar.monthrange(year,int(date[5:7]))[1]))
        result['disturbance_kind']='fire';result['burn_date_information']='day-of-year min/max and area-weighted mean among valid burned native pixels'
        result['source_observation_present']=result.source_present_area_m2>0
    else:
        valid=result.classified_valid_area_m2
        if (valid>area+1e-3).any():raise ValueError('Classified area exceeds target')
        result['unknown_classification_area_m2']=(area-valid).clip(lower=0);result['classified_valid_fraction']=valid.div(area.where(area>0))
        for code in range(1,18):result[f'lc_{code}_share_of_valid_area']=result[f'lc_{code}_area_m2'].div(valid.where(valid>0))
        if not np.allclose(result[[f'lc_{i}_area_m2' for i in range(1,18)]].sum(axis=1),valid,rtol=1e-12,atol=1e-4):raise ValueError('Category areas do not sum to classified area')
        result['period_end']=f'{year}-12-31';result['forest_age_status']='NOT_ADOPTED'
        result['landcover_temporal_caveat']='Official annual classification can be backfilled/relabelled; not independent annual forest identity'
    result['date']=date;result['period_start']=date;result['period_days']=(pd.to_datetime(result.period_end)-pd.Timestamp(date)).dt.days+1
    result['forest_map_age_years']=year-fy;result['processing_calendar_complete']=True
    if result.duplicated(['grid_id','forest_type','date']).any():raise ValueError('Duplicate auxiliary scientific key')
    return result

def run(dataset):
    state=BASE/'quality_control'/dataset;state.mkdir(parents=True,exist_ok=True)
    with process_lock(state/'.writer.lock',timeout=1):
        while not (WEIGHT_STATE/(dataset+'_weights_complete.json')).exists():time.sleep(30)
        if dataset=='D6':
            # Keep one GEE request pipeline for this Community Tier project.
            print('WAITING_FOR_D2_SEQUENTIAL_GEE_PIPELINE',flush=True)
            while not (BASE/'quality_control/climate/processing_calendar_complete.json').exists():time.sleep(60)
            initialize();ee.data.setDefaultWorkloadTag('forest-stage1c-landcover')
        else:
            common.CFG['http_proxy']=None;common.CFG['minimum_request_interval_seconds']=.10;common.HTTP_SESSION.trust_env=False
        plan=plan_for(dataset);revision=identity({'code':hash_file(__file__),'weights_code':hash_file(ROOT/'scripts/data_acquisition/stage1c_native_support.py'),
                 'domain':hash_file(META/'final_dataset_v1/spatial_grid_registry.parquet')})
        region={'region_id':'national_frozen_stage1c','bbox':plan['bbox']}
        for year in (range(2003,2021) if dataset=='D6' else range(2000,2021)):
            fy=map_year(year);map_support(fy);budget();catalog={};image=None;pre=None
            if dataset=='D8':
                for item in discover_year('D8',region,year):
                    p=item['properties'];key=(p['start_datetime'][:10],int(p['modis:horizontal-tile']),int(p['modis:vertical-tile']))
                    if key[0][:4]!=str(year):continue
                    if key not in catalog or item['id'].split('.')[-1]>catalog[key]['id'].split('.')[-1]:catalog[key]=item
                dates=[f'{year}-{month:02d}-01' for month in range(11 if year==2000 else 1,13)]
            else:
                collection=ee.ImageCollection('MODIS/061/MCD12Q1').filterDate(f'{year}-01-01',f'{year+1}-01-01')
                if collection.size().getInfo()!=1:raise ValueError('Annual landcover calendar changed')
                image=collection.first().select(['LC_Type1','QC']).toUint16().unmask(65535,False)
                pre=collection.first().select('LC_Type1').projection().getInfo();dates=[f'{year}-01-01']
            for date in dates:
                dest=(BASE/'forest_annual_attributes'/f'year={year}'/'landcover.parquet') if dataset=='D6' else (BASE/'disturbance_history/kind=fire'/f'year={year}'/(date+'.parquet'))
                receipt=state/'dates'/(date+'.json')
                if receipt.exists():
                    old=json.loads(receipt.read_text())
                    if old['revision']!=revision or hash_file(dest)!=old['sha256']:raise ValueError('Auxiliary final checkpoint changed')
                    continue
                results=[];errors=[]
                if dataset=='D8':
                    jobs=[(b,date,catalog.get((date,b['h'],b['v'])),fy,revision) for b in plan['blocks']]
                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                        futures={pool.submit(one_burn,j):j[0]['block_id'] for j in jobs}
                        for fut in concurrent.futures.as_completed(futures):
                            try:results.append(fut.result())
                            except Exception as exc:errors.append({'block':futures[fut],'error':safe_error(exc)})
                            save_json(state/'progress.json',{'date':date,'verified_blocks':len(results),'expected_blocks':len(jobs),'errors':errors})
                else:
                    for b in plan['blocks']:
                        results.append(one_landcover(b,year,image,fy,revision,pre))
                        save_json(state/'progress.json',{'date':date,'verified_blocks':len(results),'expected_blocks':len(plan['blocks'])})
                if errors:
                    save_json(state/'failures'/(date+'.json'),{'errors':errors,'unprocessed_is_not_natural_missing':True})
                    raise RuntimeError('Auxiliary native blocks failed; verified blocks retained')
                results.sort(key=lambda pair:pair[0].name)
                frame=combine([p for p,_ in results],dataset,year,date)
                dest.parent.mkdir(parents=True,exist_ok=True);tmp=dest.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,dest)
                save_json(receipt,{'revision':revision,'date':date,'sha256':hash_file(dest),'rows':len(frame),'native_blocks':len(results),
                     'network_payload_bytes':sum(p['network_payload_bytes'] for _,p in results),'processing_calendar_complete':True})
                print('NATIONAL_AUXILIARY_VERIFIED',dataset,date,len(frame),flush=True)
        save_json(state/'completion.json',{'status':'PROCESSING_COMPLETE_PENDING_NATIONAL_QA','dataset':dataset})

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',choices=['D6','D8'],required=True);run(parser.parse_args().dataset)
