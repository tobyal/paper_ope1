"""Validate vectorized native intersections against real Stage 1B weights, then build national caches."""
import concurrent.futures,json,multiprocessing,os
import numpy as np,pandas as pd
from affine import Affine
from common import ROOT,META,REPORT,hash_file,save_json,process_lock
from forest_spatial_index import native_weights,grid_record,map_year
from stage1c_native_support import STATE,weights,groups,build_plan,map_support

def validate():
    gate=json.loads((REPORT/'stage1c_cross_tile_gate.json').read_text())
    if gate['status']!='PASS':raise ValueError('Real cross-tile gate missing')
    checks=[];registry=groups()
    for ri,result in enumerate(gate['pair']):
        year=map_year(int(result['date'][:4]))
        for si,source in enumerate([s for s in result['source_records'] if s['dataset']=='D3']):
            asset=source['assets'][0];block={'block_id':f'validation_{ri}_{si}','grid_ids':[gate['grid_id']],
              'affine':asset['native_affine'],'shape':asset['shape'],'crs':asset['native_crs']}
            actual,proof=weights(block,year);actual=actual.merge(registry,on='group_index')
            reference,_=native_weights([grid_record(600,2981)],year,Affine(*asset['native_affine']),asset['native_crs'],asset['shape'])
            reference=reference.merge(registry,on=['grid_id','forest_type'])
            keys=['pixel_index','group_index'];comparison=actual.set_index(keys).area_m2.to_frame('a').join(reference.set_index(keys).area_m2.rename('b'),how='outer')
            if comparison.isna().any().any():raise ValueError('Native overlap support changed')
            error=float((comparison.a-comparison.b).abs().max()) if len(comparison) else 0.
            if error>1e-4:raise ValueError('Vectorized area mismatch')
            checks.append({'date':result['date'],'source_item':source['item'],'weighted_pixel_groups':len(comparison),
                           'maximum_absolute_area_difference_m2':error,'weight_identity':proof['identity']})
    save_json(REPORT/'stage1c_native_weight_equivalence.json',{'status':'PASS','cases':checks,
              'new_code_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_native_support.py'),
              'baseline_code_sha256':hash_file(ROOT/'scripts/data_acquisition/forest_spatial_index.py'),'atol_m2':1e-4})

def one(job):
    year,block=job;w,proof=weights(block,year);return {'year':year,'block_id':block['block_id'],'rows':len(w),'sha256':proof['sha256']}

def main():
    STATE.mkdir(parents=True,exist_ok=True)
    with process_lock(STATE/'.weights-writer.lock',timeout=1):
        validate();plan=build_plan();jobs=[(year,block) for year in [1995,2000,2005,2010,2015] for block in plan['blocks']]
        done=[]
        with concurrent.futures.ProcessPoolExecutor(max_workers=8,mp_context=multiprocessing.get_context('fork')) as pool:
            for result in pool.map(one,jobs):
                done.append(result)
                save_json(STATE/'weight_progress.json',{'verified_blocks':len(done),'expected_blocks':len(jobs),'latest':result})
                print('NATIVE_WEIGHTS',len(done),'/',len(jobs),result['year'],result['block_id'],result['rows'],flush=True)
        save_json(STATE/'weights_complete.json',{'status':'PASS','blocks':done,'expected_blocks':len(jobs)})

if __name__=='__main__':main()
