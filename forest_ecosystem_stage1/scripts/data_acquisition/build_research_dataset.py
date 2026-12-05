"""Pilot-only resumable acquisition, with chronological QA before aggregation."""
import argparse,json,time,collections,datetime as dt
import numpy as np,pandas as pd
from common import *
from stream_stac import discover_year,read_item,get_window
from forest_spatial_index import *
from native_quality_control import evi,gpp,period,observation_doy,QC_SHA,QC_VERSION
from aggregate_evi import aggregate,targets_from_attributes
from processing_store import Store,code_version,check_budget

def grids_for(region):
    return [grid_record(r,c) for r in range(region['grid_row_start'],region['grid_row_start']+region['height']) for c in range(region['grid_col_start'],region['grid_col_start']+region['width'])]

def calendar(year):return [(dt.date(year,1,1)+dt.timedelta(days=n)).isoformat() for n in range(0,(dt.date(year+1,1,1)-dt.date(year,1,1)).days,8)]

def pair_signature(region,year,date,fy,version):
    return dict(dataset='PAIR',region=region['region_id'],year=year,date=date,grid_version=GRID_VERSION,forest_map_year=fy,qa_sha256=QC_SHA,code_version=version,grids=region['grid_ids'],forest_map_sha256=hash_file(RAW/f'forest_type_cvp/{fy}pnf.tif'),area_method=AREA_VERSION,products=['modis-09A1-061','modis-17A2HGF-061'],native_source_support='same tile, date and native window as individually recorded D3/D4 signatures')

def combine(frames,prefix):
    """Disjoint native tiles: add moments, then derive population mean/std."""
    if len(frames)==1:return frames[0]
    a=pd.concat(frames,ignore_index=True);rows=[]
    for _,group in a.groupby(['grid_id','forest_type'],sort=True):
        r=group.iloc[0].to_dict();w=float(group.weight_sum.sum());sx=float(group.weighted_sum.sum());sx2=float(group.weighted_sum_of_squares.sum())
        r.update(weight_sum=w,weighted_sum=sx,weighted_sum_of_squares=sx2)
        r[prefix+'_weighted_mean']=sx/w if w else np.nan;r[prefix+'_weighted_std']=np.sqrt(max(0,sx2/w-(sx/w)**2)) if w else np.nan
        for key in [prefix+'_valid_pixel_count',prefix+'_valid_area_m2','qa_rejected_pixel_count','source_supported_area_m2']:r[key]=group[key].sum()
        target=r[prefix+'_target_area_m2'];r[prefix+'_valid_area_fraction']=w/target if target else np.nan;r['sufficient_valid_forest_area']=bool(target>0 and w/target>=.5)
        if w>target*(1+1e-6):raise ValueError('Overlapping source tiles or repeated source item')
        if prefix=='evi':
            good=group.weight_sum>0;r['evi_observation_doy_min']=group.loc[good,'evi_observation_doy_min'].min();r['evi_observation_doy_max']=group.loc[good,'evi_observation_doy_max'].max();r['evi_observation_doy_mean']=float(np.dot(group.loc[good,'evi_observation_doy_mean'],group.loc[good,'weight_sum'])/w) if w else np.nan
        rows.append(r)
    return pd.DataFrame(rows)

def run_modis(regions,years=range(2003,2021),max_dates=None):
    store=Store();version=code_version();done=0;consecutive_failures=0
    for region in regions:
        grids=grids_for(region)
        for year in years:
            check_budget()
            fy=map_year(year);_,attrs=forest_pieces(grids,fy);targets=targets_from_attributes(attrs)
            bydate={}
            for dataset in ['D3','D4']:
                found=discover_year(dataset,region,year);group=collections.defaultdict(list)
                for item in found:
                    if item['properties']['start_datetime'][:4]!=str(year):continue
                    try:get_window(item,region['bbox'])
                    except ValueError:continue
                    group[period(item)[0].isoformat()].append(item)
                bydate[dataset]=group
            for date in calendar(year):
                paired={};completed_any=False
                psig=pair_signature(region,year,date,fy,version);need_pair=not store.cached(psig)
                for dataset,prefix in [('D3','evi'),('D4','gpp')]:
                    items=bydate[dataset].get(date,[])
                    sig=dict(dataset=dataset,region=region['region_id'],year=year,date=date,product=REGISTRY[dataset]['collection'],sources=[dict(item=x['id'],window=list(get_window(x,region['bbox']).flatten())) for x in items],grid_version=GRID_VERSION,grids=region['grid_ids'],forest_map_year=fy,forest_map_sha256=hash_file(RAW/f'forest_type_cvp/{fy}pnf.tif'),qa_sha256=QC_SHA,area_method=AREA_VERSION,code_version=version)
                    already_verified=store.cached(sig)
                    if already_verified and not need_pair:continue
                    started=time.monotonic()
                    try:
                        if not items:raise ValueError('No source product for expected date')
                        tiles=[(i['properties']['modis:horizontal-tile'],i['properties']['modis:vertical-tile']) for i in items]
                        if len(set(tiles))!=len(tiles):raise ValueError('Multiple source versions for same tile/date require review')
                        frames=[];provenance=[]
                        for item,tile in zip(items,tiles):
                            raw,prov,af,crs=read_item(dataset,item,bbox=region['bbox']);start,end,days=period(item)
                            weights,index=native_weights(grids,fy,af,crs,next(iter(raw.values())).shape)
                            values,valid,qc=evi(raw,start,end) if dataset=='D3' else gpp(raw)
                            obs=observation_doy(raw['sur_refl_day_of_year'],start,end)[0] if dataset=='D3' else None
                            frame=aggregate(values,valid,weights,targets,prefix,obs);frames.append(frame)
                            provenance.append(dict(item=item['id'],assets=prov,quality_control=qc,spatial_index=index))
                            paired[(dataset,tile)]=(values,valid,weights,af,crs,obs,end)
                        frame=combine(frames,prefix);frame['date']=date;frame['period_start']=date;frame['period_end']=str(end);frame['period_days']=days;frame['forest_map_age_years']=year-fy;frame['forest_identity_uncertainty']='lagged 1km five-year snapshot; not annual identity';frame['qa_version']=QC_VERSION
                        if dataset=='D4':frame['units']='kg C / m2 / composite period'
                        else:
                            frame['evi_observation_doy_basis']='unwrapped relative to composite-start year'
                            for bound in ['min','max']:
                                frame['evi_observation_date_'+bound]=[(dt.date(year,1,1)+dt.timedelta(days=int(d)-1)).isoformat() if pd.notna(d) else None for d in frame['evi_observation_doy_'+bound]]
                            frame['crosses_calendar_year']=end.year!=year
                        if not already_verified:
                            store.save(sig,frame,dict(items=provenance,runtime_seconds=time.monotonic()-started,network_payload_bytes=sum(p['network_payload_bytes'] for a in provenance for p in a['assets']),temporary_peak_disk_bytes=0))
                        completed_any=True;consecutive_failures=0
                    except Exception as error:
                        if not already_verified:store.failure(sig,error)
                        consecutive_failures+=1;log('MODIS_STREAM_FAILED',dataset=dataset,region=region['region_id'],date=date,error=safe_error(error))
                # Pair only actual common pixel support, with no interpolation.
                pairframes=[]
                for ds,tile in list(paired):
                    if ds!='D3' or ('D4',tile) not in paired:continue
                    a,av,w,af,ac,obs,_=paired[('D3',tile)];b,bv,_,bf,bc,_,gpp_end=paired[('D4',tile)]
                    if ac!=bc or a.shape!=b.shape or not np.allclose(list(af),list(bf),rtol=0,atol=1e-6):raise ValueError('Paired product grids differ')
                    both=av&bv&(obs<=gpp_end.timetuple().tm_yday);ea=aggregate(a,both,w,targets,'evi');ga=aggregate(b,both,w,targets,'gpp');ea['gpp_weighted_mean']=ga.gpp_weighted_mean;ea['gpp_valid_area_m2']=ga.gpp_valid_area_m2;ea['paired_period_end']=str(gpp_end);ea['evi_next_year_observations_excluded_from_pairing']=True;pairframes.append(ea)
                if len(pairframes)==1:
                    pf=pairframes[0];pf['date']=date
                    store.save(psig,pf,dict(method='intersection of native EVI and GPP valid masks within GPP temporal support',no_interpolation=True))
                done+=int(completed_any)
                if completed_any and done%8==0:store.export()
                if completed_any:log('MODIS_STRUCTURED_DATE',region=region['region_id'],date=date,completed_dates_this_run=done)
                if max_dates is not None and done>=max_dates:store.export();return
                if consecutive_failures>=3:store.export();return
            store.export()

if __name__=='__main__':
    import datetime as dt
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['modis','era5'],required=True);p.add_argument('--max-dates',type=int);p.add_argument('--year',type=int);args=p.parse_args()
    validation=json.loads((REPORT/'streaming_validation_result.json').read_text())
    if validation['status']!='PASS' or validation['qa_sha256']!=QC_SHA:raise ValueError('Current QA has not passed real-data comparison')
    regions=json.loads((META/'pilot_regions.json').read_text())['regions']
    with process_lock(META/f'.{args.mode}-streaming.lock',timeout=1):
        if args.mode=='modis':run_modis(regions,[args.year] if args.year else range(2003,2021),args.max_dates)
        else:
            from extract_era5 import run
            run(regions,[args.year] if args.year else range(1981,2021))
