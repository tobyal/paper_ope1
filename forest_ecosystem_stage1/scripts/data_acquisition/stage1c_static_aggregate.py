"""National native SRTM terrain and Hansen loss; consume only verified files."""
import argparse,concurrent.futures,json,multiprocessing,os,time
from pathlib import Path
import numpy as np,pandas as pd,rasterio,shapely
from rasterio.windows import Window
from shapely.strtree import STRtree
from common import ROOT,RAW,META,REPORT,hash_file,save_json,process_lock,safe_error
from forest_spatial_index import map_year
from stage1c_native_support import BASE,map_support,identity
from stage1c_static_geometry import pixel_support,native_slope,ownership_polygon
from stage1c_climate import budget

MAPS={};TREES={};VERIFIED={};REVISION=None
YEARS={'D7':[1990,1995,2000,2005,2010,2015,2020],'D9':[2000,2005,2010,2015]}
STATE=BASE/'quality_control/static_aggregation'

def verified_file(path):
    path=Path(path);proof=path.with_suffix(path.suffix+'.verified.json')
    if not path.exists() or not proof.exists():return None
    stat=path.stat();key=(str(path),stat.st_size,stat.st_mtime_ns)
    if key in VERIFIED:return VERIFIED[key]
    row=json.loads(proof.read_text())
    if row['actual_bytes']!=stat.st_size or row['sha256']!=hash_file(path):raise ValueError('Static source file integrity failed')
    result={'path':str(path),'sha256':row['sha256'],'bytes':stat.st_size};VERIFIED[key]=result;return result

def source_inputs(item,plan):
    folder='srtm' if item['dataset']=='D7' else 'hansen';path=RAW/folder/item['filename'];main=verified_file(path)
    if main is None:return None
    result={'main':main,'neighbors':{}}
    if item['dataset']=='D9':
        mask=verified_file(path.with_name(path.name.replace('lossyear','datamask')))
        if mask is None:return None
        result['datamask']=mask
    else:
        wanted={r['filename'] for r in plan['sources'] if r['dataset']=='D7'}
        for direction,dy,dx in [('north',1,0),('south',-1,0),('west',0,-1),('east',0,1)]:
            name=f'N{item["south"]+dy:02d}E{item["west"]+dx:03d}.tif';neighbor=verified_file(RAW/'srtm'/name)
            if neighbor is None and name in wanted:return None # not a natural missing neighbour
            result['neighbors'][direction]=neighbor
    return result

def terrain_arrays(ds,inputs):
    h,w=ds.shape;halo=np.full((h+2,w+2),np.nan);z=ds.read(1).astype(float);z[z==ds.nodata]=np.nan;halo[1:-1,1:-1]=z
    for direction,proof in inputs['neighbors'].items():
        if proof is None:continue
        with rasterio.open(proof['path']) as neighbor:
            if neighbor.shape!=ds.shape or not np.allclose([neighbor.transform.a,neighbor.transform.e],[ds.transform.a,ds.transform.e],rtol=0,atol=1e-12):raise ValueError('SRTM halo native grid differs')
            window={'north':Window(0,h-2,w,1),'south':Window(0,1,w,1),'west':Window(w-2,0,1,h),'east':Window(1,0,1,h)}[direction]
            arr=neighbor.read(1,window=window).astype(float).ravel();arr[arr==neighbor.nodata]=np.nan
            if direction=='north':halo[0,1:-1]=arr
            elif direction=='south':halo[-1,1:-1]=arr
            elif direction=='west':halo[1:-1,0]=arr
            else:halo[1:-1,-1]=arr
    return z,native_slope(halo,ds.transform)

def read_sparse(ds,indices):
    rr=indices//ds.width;cc=indices%ds.width
    r0=int(rr.min());c0=int(cc.min());win=Window(c0,r0,int(cc.max())-c0+1,int(rr.max())-r0+1)
    return ds.read(1,window=win)[rr-r0,cc-c0]

def one_tile(job):
    item,inputs=job;dataset=item['dataset'];tile=Path(item['filename']).stem
    west=item['west'];south=item['south'] if dataset=='D7' else item['north']-10;size=1 if dataset=='D7' else 10
    ownership=ownership_polygon(west,south,west+size,south+size)
    results=[]
    with rasterio.open(inputs['main']['path']) as ds:
        if dataset=='D7':elevation,slope=terrain_arrays(ds,inputs);mask=None
        else:
            mask=rasterio.open(inputs['datamask']['path'])
            if mask.shape!=ds.shape or mask.transform!=ds.transform:raise ValueError('Hansen loss/datamask native grids differ')
        try:
            for year in YEARS[dataset]:
                path=STATE/dataset/'tiles'/f'forest_map_year={year}'/(tile+'.parquet');proof=path.with_suffix('.json')
                sig=identity({'revision':REVISION,'dataset':dataset,'source':inputs,'year':year,'CVP':hash_file(RAW/f'forest_type_cvp/{year}pnf.tif')})
                if proof.exists():
                    prior=json.loads(proof.read_text())
                    if prior['identity']!=sig or hash_file(path)!=prior['sha256']:raise ValueError('Static tile checkpoint changed')
                    results.append(prior);continue
                support=MAPS[year];selected=TREES[year].query(ownership,predicate='intersects');records=[]
                for index in sorted(selected):
                    target=support.iloc[index];poly=shapely.intersection(target.geometry,ownership)
                    if poly.is_empty or poly.area<=1e-6:continue
                    pixels,area=pixel_support(poly,ds.transform,ds.shape)
                    if not len(pixels):continue
                    row={'group_index':int(target.group_index),'forest_map_year':year,'source_supported_area_m2':float(area.sum())}
                    if dataset=='D7':
                        for name,values in [('elevation',elevation),('slope',slope)]:
                            v=values.ravel()[pixels];good=np.isfinite(v);a=area[good];v=v[good]
                            row.update({name+'_valid_area_m2':float(a.sum()),name+'_weighted_sum':float(np.dot(a,v)),name+'_weighted_sum_of_squares':float(np.dot(a,v*v))})
                    else:
                        loss=read_sparse(ds,pixels);landmask=read_sparse(mask,pixels)
                        if not np.isin(landmask,[0,1,2]).all():raise ValueError('Unknown Hansen datamask code')
                        if not np.isin(loss,np.arange(26)).all():raise ValueError('Unknown Hansen v1.13 loss year code')
                        land=landmask==1;hist=np.bincount(loss[land].astype(int),weights=area[land],minlength=26)
                        row['valid_land_area_m2']=float(area[land].sum());row['known_water_area_m2']=float(area[landmask==2].sum())
                        for code,value in enumerate(hist):row[f'loss_code_{code}_area_m2']=float(value)
                    records.append(row)
                frame=pd.DataFrame(records)
                if frame.empty:frame=pd.DataFrame({'group_index':pd.Series(dtype='int32'),'forest_map_year':pd.Series(dtype='int16'),'source_supported_area_m2':pd.Series(dtype=float)})
                path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
                receipt={'identity':sig,'revision':REVISION,'source_inputs':inputs,'forest_map_year':year,'rows':len(frame),'sha256':hash_file(path),
                    'source_affine':list(ds.transform)[:6],'source_shape':list(ds.shape),'source_crs':str(ds.crs),'tile_owned_bbox':[west,south,west+size,south+size],
                    'ownership_policy':'Disjoint integer-degree SRTM tiles split shared boundary pixel footprints; no doubled geographic area.',
                    'temporary_cache':False,'missing_halo_neighbors':[k for k,v in inputs['neighbors'].items() if v is None]}
                save_json(proof,receipt);results.append(receipt);print('STATIC_NATIVE_AGGREGATE',dataset,tile,year,len(frame),flush=True)
        finally:
            if mask is not None:mask.close()
    save_json(STATE/dataset/'completed_tiles'/(tile+'.json'),{'revision':REVISION,'source_inputs':inputs,'map_receipts':[r['identity'] for r in results]})
    return {'tile':tile,'maps':len(results)}

def merge(dataset,items):
    audits=[]
    for year in YEARS[dataset]:
        frames=[pd.read_parquet(STATE/dataset/'tiles'/f'forest_map_year={year}'/(Path(i['filename']).stem+'.parquet')) for i in items]
        frames=[f for f in frames if len(f)];f=pd.concat(frames,ignore_index=True);cols=[c for c in f if c not in ['group_index','forest_map_year']]
        grouped=f.groupby('group_index',sort=True)[cols].sum().reindex(MAPS[year].group_index,fill_value=0)
        result=MAPS[year].drop(columns='geometry').reset_index(drop=True).join(grouped.reset_index(drop=True));target=result.target_area_m2
        tolerance=np.maximum(1.,target*1e-6);excess=(result.source_supported_area_m2-target).clip(lower=0)
        if (excess>tolerance).any():raise ValueError('Overlapping static tile geometry exceeds numerical area tolerance')
        result['native_area_numerical_excess_m2']=excess;result['unsupported_source_area_m2']=(target-result.source_supported_area_m2).clip(lower=0)
        result['processing_calendar_complete']=True;result['geometry_precision_relative_tolerance']=1e-6
        if dataset=='D7':
            for prefix in ['elevation','slope']:
                a=result[prefix+'_valid_area_m2'];mean=result[prefix+'_weighted_sum'].div(a.where(a>0))
                result[prefix+'_mean']=mean;result[prefix+'_std']=np.sqrt(np.maximum(0,result[prefix+'_weighted_sum_of_squares'].div(a.where(a>0))-mean**2))
                result[prefix+'_valid_fraction']=a.div(target.where(target>0));result[prefix+'_unknown_area_m2']=(target-a).clip(lower=0)
            result['elevation_units']='m';result['slope_units']='degree';result['terrain_temporal_support']='SRTM static circa February 2000; surface elevation, not an annual or necessarily bare-earth observation'
            dest=BASE/'forest_annual_attributes/terrain'/f'forest_map_year={year}'/'terrain.parquet'
            outputs=[(dest,result)]
        else:
            land=result.valid_land_area_m2;result['unknown_area_m2']=(target-land-result.known_water_area_m2).clip(lower=0)
            result['post_2020_loss_area_m2']=result[[f'loss_code_{i}_area_m2' for i in range(21,26)]].sum(axis=1)
            if not np.allclose(result[[f'loss_code_{i}_area_m2' for i in range(26)]].sum(axis=1),land,rtol=1e-12,atol=1e-4):raise ValueError('Hansen loss code areas do not sum to land area')
            outputs=[]
            for observation_year in range(2001,2021):
                if map_year(observation_year)!=year:continue
                out=result.copy();out['date']=f'{observation_year}-01-01';out['period_start']=out.date;out['period_end']=f'{observation_year}-12-31'
                out['annual_loss_area_m2']=out[f'loss_code_{observation_year-2000}_area_m2'].where(land>0)
                out['annual_loss_fraction']=out.annual_loss_area_m2.div(land.where(land>0));out['forest_map_age_years']=observation_year-year
                out['disturbance_kind']='forest_loss';out['disturbance_date_uncertainty']='Annual code only; day and cause unknown; later loss does not exclude historical samples.'
                outputs.append((BASE/'disturbance_history/kind=forest_loss'/f'year={observation_year}'/'loss.parquet',out))
        for dest,table in outputs:
            keys=['grid_id','forest_type']+(['date'] if 'date' in table else [])
            if table.duplicated(keys).any():raise ValueError('Duplicate static scientific key')
            dest.parent.mkdir(parents=True,exist_ok=True);tmp=dest.with_suffix('.parquet.part');table.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,dest)
            save_json(STATE/dataset/'final_receipts'/(dest.parent.name+'_'+dest.name+'.json'),{'path':str(dest.relative_to(ROOT)),'sha256':hash_file(dest),'rows':len(table),'revision':REVISION})
        audits.append({'forest_map_year':year,'groups':len(result),'max_excess_area_m2':float(excess.max()),'unsupported_area_m2':float(result.unsupported_source_area_m2.sum())})
    save_json(STATE/dataset/'completion.json',{'status':'PROCESSING_COMPLETE_PENDING_NATIONAL_QA','revision':REVISION,'maps':audits})

def main(dataset):
    global REVISION
    state=STATE/dataset;state.mkdir(parents=True,exist_ok=True)
    with process_lock(state/'.writer.lock',timeout=1):
        gate=json.loads((REPORT/'stage1c_static_geometry_gate.json').read_text())
        geometry=hash_file(ROOT/'scripts/data_acquisition/stage1c_static_geometry.py')
        if gate['status']!='PASS' or gate['implementation_sha256']!=geometry:raise ValueError('Real static geometry gate missing')
        plan=json.loads((BASE/'quality_control/static_sources/source_plan.json').read_text())
        items=[i for i in plan['sources'] if i['dataset']==dataset and (dataset=='D7' or i['band']=='lossyear')]
        REVISION=identity({'driver':hash_file(__file__),'geometry':geometry,'groups':hash_file(META/'final_dataset_v1/forest_group_registry.parquet'),'plan':plan['domain_sha256']})
        for year in YEARS[dataset]:
            MAPS[year]=map_support(year);TREES[year]=STRtree(MAPS[year].geometry.to_numpy())
        while True:
            jobs=[];done=0;pending=[]
            for item in items:
                receipt=state/'completed_tiles'/(Path(item['filename']).stem+'.json')
                if receipt.exists():
                    if json.loads(receipt.read_text())['revision']!=REVISION:raise ValueError('Static completion revision changed')
                    done+=1;continue
                inputs=source_inputs(item,plan)
                if inputs is None:pending.append(item['filename'])
                else:jobs.append((item,inputs))
            save_json(state/'progress.json',{'completed_tiles':done,'expected_tiles':len(items),'ready_tiles':len(jobs),'waiting_for_verified_sources_or_halos':pending})
            if done==len(items):
                # Source catalog gaps require explicit evidence, not guessed zero.
                if dataset=='D7' and not (REPORT/'stage1c_srtm_missing_tile_audit.json').exists():time.sleep(30);continue
                merge(dataset,items);break
            if not jobs:time.sleep(30);continue
            budget()
            with concurrent.futures.ProcessPoolExecutor(max_workers=4,mp_context=multiprocessing.get_context('fork')) as pool:
                futures={pool.submit(one_tile,job):job[0]['filename'] for job in jobs}
                for future in concurrent.futures.as_completed(futures):
                    try:future.result()
                    except Exception as exc:
                        save_json(state/'failures'/(futures[future]+'.json'),{'error':safe_error(exc),'unprocessed_is_not_natural_missing':True});raise

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',choices=['D7','D9'],required=True);main(parser.parse_args().dataset)
