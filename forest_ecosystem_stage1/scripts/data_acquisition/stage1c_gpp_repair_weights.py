"""Exact source footprints and conservative common support for the GEE repair.

PC and GEE publish the same MODIS pixel lattice at slightly different numerical
coordinate precision. Independent GPP uses actual GEE polygons. Common support
uses the intersection of corresponding native pixel footprints; microscopic
off-diagonal slivers are excluded and their true area is explicitly audited.
No raster resampling or weight substitution is performed.
"""
import concurrent.futures,json,multiprocessing,os
import numpy as np,pandas as pd,shapely
from affine import Affine
from pyproj import Transformer
from common import ROOT,REPORT,save_json,hash_file,process_lock
from forest_spatial_index import cvp_crs
from stage1c_native_support import STATE as WEIGHTS,map_support,weights,identity
from stage1c_gpp_repair_source import STATE

def pixel_polygons(affine,crs,pixels,width):
    af=Affine(*affine);r=pixels//width;c=pixels%width;t=np.linspace(0,1,5)
    dc=np.r_[t,np.ones(5),1-t,np.zeros(5)];dr=np.r_[np.zeros(5),t,np.ones(5),1-t]
    x,y=af*(c[:,None]+dc[None,:],r[:,None]+dr[None,:]);tr=Transformer.from_crs(crs,cvp_crs(),always_xy=True)
    xx,yy=tr.transform(x,y);return shapely.polygons(np.stack([xx,yy],axis=-1))

def verified_weights(path):
    proof=json.loads(path.with_suffix('.json').read_text())
    if hash_file(path)!=proof['sha256']:raise ValueError('Native weight file changed')
    return pd.read_parquet(path),proof

def one(block):
    year=2010;bid=block['block_id'];original=WEIGHTS/'weights'/f'forest_map_year={year}'/(bid+'.parquet')
    pc,pc_proof=verified_weights(original)
    # Reuse the already completed D6 geometry only after exact numeric and CRS
    # equality to the actual GPP footprint, with the original receipt retained.
    d6plan=json.loads((WEIGHTS/'D6_native_plan.json').read_text())
    d6=next(b for b in d6plan['blocks'] if b['block_id']==bid+'_D6')
    if d6['affine']==block['affine'] and d6['crs']==block['crs']:
        gp=WEIGHTS/'weights'/f'forest_map_year={year}'/(bid+'_D6.parquet');gw,gproof=verified_weights(gp)
    else:
        gb=block|{'block_id':bid+'_GPPGEE2014'};gw,gproof=weights(gb,year);gp=ROOT/gproof['path']
    path=STATE/'joint_weights'/(bid+'.parquet');receipt=path.with_suffix('.json')
    sig=identity({'block':block,'pc_weights':pc_proof['sha256'],'gpp_weights':gproof['sha256'],'geometry_code':hash_file(__file__)})
    if receipt.exists():
        proof=json.loads(receipt.read_text())
        if proof['identity']!=sig or hash_file(path)!=proof['sha256']:raise ValueError('Repair joint weights changed')
        return proof
    target=map_support(year);rows=[]
    for offset in range(0,len(pc),8192):
        selected=pc.iloc[offset:offset+8192];pixels=selected.pixel_index.to_numpy(int);groups=selected.group_index.to_numpy(int)
        a=pixel_polygons(block['reference_affine'],block['crs'],pixels,block['shape'][1])
        b=pixel_polygons(block['affine'],block['crs'],pixels,block['shape'][1])
        common=shapely.intersection(a,b);area=shapely.area(shapely.intersection(common,target.geometry.to_numpy()[groups]))
        if np.any(area>selected.area_m2.to_numpy()+1e-5):raise ValueError('Common footprint exceeds original native support')
        result=selected.copy();result['area_m2']=area;rows.append(result[result.area_m2>1e-6])
    joint=pd.concat(rows,ignore_index=True) if rows else pc.copy()
    path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_suffix('.parquet.part');joint.to_parquet(temp,index=False,compression='zstd');os.replace(temp,path)
    result={'identity':sig,'sha256':hash_file(path),'path':str(path.relative_to(ROOT)),'block_id':bid,'rows':len(joint),
      'PC_weights_path':str(original.relative_to(ROOT)),'PC_weights_sha256':pc_proof['sha256'],
      'GEE_weights_path':str(gp.relative_to(ROOT)),'GEE_weights_sha256':gproof['sha256'],
      'reused_exact_D6_footprints':gp.name.endswith('_D6.parquet'),'no_raster_resampling':True,
      'common_support_policy':'Exact CVP-area intersections of corresponding native pixel footprints; micrometre off-diagonal slivers conservatively excluded and bounded nationally.'}
    save_json(receipt,result);return result

def main():
    with process_lock(STATE/'.weights-writer.lock',timeout=1):
        plan=json.loads((STATE/'native_plan.json').read_text());done=[];map_support(2010)
        with concurrent.futures.ProcessPoolExecutor(max_workers=8,mp_context=multiprocessing.get_context('fork')) as pool:
            for proof in pool.map(one,plan['blocks']):
                done.append(proof);save_json(STATE/'weights_progress.json',{'verified_blocks':len(done),'expected_blocks':len(plan['blocks'])})
                print('GPP_REPAIR_WEIGHTS_VERIFIED',len(done),'/',len(plan['blocks']),flush=True)
        target=map_support(2010).target_area_m2.to_numpy();sums={k:np.zeros(len(target)) for k in ['PC','GEE','joint']}
        for proof in done:
            for key,p in [('PC',proof['PC_weights_path']),('GEE',proof['GEE_weights_path']),('joint',proof['path'])]:
                w=pd.read_parquet(ROOT/p);sums[key]+=np.bincount(w.group_index.to_numpy(int),weights=w.area_m2.to_numpy(),minlength=len(target))
        tolerance=np.maximum(.01,target*1e-8)
        if np.any(np.abs(sums['GEE']-target)>tolerance):raise ValueError('Independent GPP area conservation failed')
        if np.any(sums['joint']>np.minimum(sums['PC'],sums['GEE'])+1e-3):raise ValueError('Common area is not a subset of both sources')
        excluded=np.maximum(sums['PC'],sums['GEE'])-sums['joint']
        if np.any(excluded>np.maximum(1.,target*1e-6)):raise ValueError('Coordinate-precision sliver exclusion exceeds tolerance')
        result={'status':'PASS','native_plan_sha256':hash_file(STATE/'native_plan.json'),'geometry_code_sha256':hash_file(__file__),
          'blocks':len(done),'forest_map_year':2010,'reused_D6_exact_weight_blocks':sum(p['reused_exact_D6_footprints'] for p in done),
          'maximum_GEE_area_error_m2':float(np.max(np.abs(sums['GEE']-target))),
          'maximum_common_footprint_excluded_area_m2':float(excluded.max()),
          'maximum_relative_common_footprint_excluded_area':float(np.divide(excluded,target,out=np.zeros(len(target)),where=target>0).max()),
          'common_support_tolerance':'max(1 m2, 1e-6 of target); actual excluded areas retained per forest group',
          'no_resampling':True,'QA_unchanged':True}
        frame=map_support(2010)[['group_index','grid_id','forest_type','target_area_m2']].copy()
        for key,value in sums.items():frame[key+'_supported_area_m2']=value
        frame['coordinate_precision_common_excluded_area_m2']=excluded
        frame.to_parquet(STATE/'common_footprint_area_audit.parquet',index=False,compression='zstd')
        save_json(STATE/'weights_complete.json',result);save_json(REPORT/'stage1c_gpp_repair_geometry_gate.json',result)
        print('GPP_REPAIR_GEOMETRY_PASS',result,flush=True)

if __name__=='__main__':main()
