"""Use each auxiliary product's actual native affine, including micrometre rounding."""
import argparse,concurrent.futures,json,multiprocessing
import numpy as np
from affine import Affine
from common import META,REPORT,save_json,hash_file,process_lock
from stage1c_native_support import STATE,build_plan,weights,map_support
from stream_stac import discover_year
from server_gee import initialize

def plan_for(dataset):
    path=STATE/(dataset+'_native_plan.json')
    if path.exists():return json.loads(path.read_text())
    original=build_plan();templates={};pre=None
    if dataset=='D8':
        items=discover_year('D8',{'region_id':'national_frozen_stage1c','bbox':original['bbox']},2000)
        for item in items:
            p=item['properties'];key=(int(p['modis:horizontal-tile']),int(p['modis:vertical-tile']))
            templates[key]=p
    else:
        import ee
        initialize();pre=ee.ImageCollection('MODIS/061/MCD12Q1').filterDate('2003-01-01','2004-01-01').first().select('LC_Type1').projection().getInfo()
    blocks=[];shifts=[]
    for b in original['blocks']:
        if dataset=='D8':
            p=templates[(b['h'],b['v'])];af=Affine(*p['proj:transform'])*Affine.translation(*b['window'][:2]);crs=p['proj:wkt2']
        else:
            if pre['crs']!='SR-ORG:6974':raise ValueError('Unexpected GEE MODIS CRS identifier')
            af=Affine(*pre['transform'])*Affine.translation(b['h']*2400+b['window'][0],b['v']*2400+b['window'][1]);crs=b['crs']
        ref=Affine(*b['affine']);h,w=b['shape'];corners=np.array([[0,0],[w,0],[0,h],[w,h]]).T
        delta=float(np.max(np.abs(np.asarray(af*corners)-np.asarray(ref*corners))))
        # Guard accidental wrong products/geometries. Actual weights below are
        # recomputed on the source geometry, not substituted reference weights.
        if delta>1e-3:raise ValueError('Auxiliary native footprint differs by more than numerical coordinate precision')
        shifts.append(delta);blocks.append(b|{'block_id':b['block_id']+'_'+dataset,'affine':list(af)[:6],'crs':crs})
    result=original|{'dataset':dataset,'blocks':blocks,'native_projection':pre,'maximum_reference_corner_difference_m':max(shifts),
        'weight_policy':'Recompute exact CVP intersections using this product native affine; no resampling, no substituted geometry.'}
    save_json(path,result);return result

def one(job):
    year,block=job;frame,proof=weights(block,year)
    return {'year':year,'block_id':block['block_id'],'rows':len(frame),'sha256':proof['sha256']}

def main(dataset):
    with process_lock(STATE/('.'+dataset+'-weights-writer.lock'),timeout=1):
        plan=plan_for(dataset);years=[1995,2000,2005,2010,2015] if dataset=='D8' else [2000,2005,2010,2015]
        jobs=[(year,b) for year in years for b in plan['blocks']];done=[]
        with concurrent.futures.ProcessPoolExecutor(max_workers=8,mp_context=multiprocessing.get_context('fork')) as pool:
            for result in pool.map(one,jobs):
                done.append(result);save_json(STATE/(dataset+'_weight_progress.json'),{'verified_blocks':len(done),'expected_blocks':len(jobs),'latest':result})
                print('AUXILIARY_WEIGHTS',dataset,len(done),'/',len(jobs),flush=True)
        audit=[]
        import pandas as pd
        for year in years:
            support=map_support(year);area=np.zeros(len(support))
            for b in plan['blocks']:
                p=STATE/'weights'/f'forest_map_year={year}'/(b['block_id']+'.parquet');w=pd.read_parquet(p)
                area+=np.bincount(w.group_index.to_numpy(),weights=w.area_m2.to_numpy(),minlength=len(support))
            delta=np.abs(area-support.target_area_m2.to_numpy())
            # Actual published MODIS tile edges can differ at micrometre scale.
            # Report real error, fail above 1 m2 (well below one native pixel).
            if delta.max()>1.:raise ValueError('Auxiliary native tile area conservation exceeds 1 m2')
            audit.append({'forest_map_year':year,'max_absolute_area_error_m2':float(delta.max()),'max_relative_error':float(np.max(np.divide(delta,support.target_area_m2,where=support.target_area_m2>0,out=np.zeros(len(delta)))))})
        save_json(REPORT/('stage1c_'+dataset+'_native_area_conservation.json'),{'status':'PASS','maps':audit,'absolute_tolerance_m2':1.,'native_plan_sha256':hash_file(STATE/(dataset+'_native_plan.json'))})
        save_json(STATE/(dataset+'_weights_complete.json'),{'status':'PASS','blocks':done,'expected_blocks':len(jobs)})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',choices=['D6','D8'],required=True);main(p.parse_args().dataset)
