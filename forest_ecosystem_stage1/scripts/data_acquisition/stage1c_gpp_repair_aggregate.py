"""Publish full 2014 ecology with same-product GPP repair and exact common area."""
import concurrent.futures,datetime as dt,functools,json,multiprocessing,os,time
from pathlib import Path
import numpy as np,pandas as pd
from common import ROOT,META,REPORT,hash_file,save_json,process_lock,safe_error
from stage1c_native_support import BASE,map_support,identity,groups
from stage1c_gpp_repair_source import STATE
from stage1c_gpp_repair_weights import verified_weights
from stage1c_modis import moments,combine,source_by_tile,worker_session
from stage1c_blockset_reader import read_blockset
from native_quality_control import evi,gpp,period,observation_doy,QC_SHA
from stage1c_adaptive_runtime import cached_budget

SOURCE_INDEX={};PLAN=None;REVISION=None

@functools.lru_cache(maxsize=8)
def native_batch(path,expected):
    path=Path(path)
    if hash_file(path)!=expected:raise ValueError('GPP repair raw checkpoint changed')
    with np.load(path) as source:return source['raw']

def block_done(block,date,item):
    path=STATE/'ecology_blocks'/date/(block['block_id']+'.parquet');receipt=path.with_suffix('.json')
    signature=identity({'revision':REVISION,'block':block['block_id'],'date':date,'D3_item':item['id'] if item else None})
    if receipt.exists():
        proof=json.loads(receipt.read_text())
        if proof['identity']!=signature or hash_file(path)!=proof['sha256']:raise ValueError('Repaired ecological checkpoint changed')
        return path,proof
    return None

def process_tile(job):
    blocks,date,item=job;done=[];pending=[]
    for block in blocks:
        prior=block_done(block,date,item)
        if prior:done.append(prior)
        else:pending.append(block)
    if not pending:return done
    populated=[];weight_records={}
    for block in pending:
        proof=json.loads((STATE/'joint_weights'/(block['block_id']+'.json')).read_text());weight_records[block['block_id']]=proof
        if proof['rows'] or json.loads((ROOT/proof['PC_weights_path']).with_suffix('.json').read_text())['rows']:populated.append(block)
    # EVI retains its own PC native affine; source GPP uses the actual GEE grid.
    pcblocks=[b|{'affine':b['reference_affine']} for b in populated]
    evraw=read_blockset('D3',item,pcblocks) if item is not None else {}
    target=map_support(2010)
    for block in pending:
        bid=block['block_id'];weight=weight_records[bid]
        ew,ep=verified_weights(ROOT/weight['PC_weights_path']);gw,gp=verified_weights(ROOT/weight['GEE_weights_path']);jw,jp=verified_weights(ROOT/weight['path'])
        ids=np.unique(np.r_[ew.group_index.to_numpy(int),gw.group_index.to_numpy(int),jw.group_index.to_numpy(int)])
        source=SOURCE_INDEX[(bid,date)];raw=native_batch(str(ROOT/source['path']),source['sha256'])[source['dates'].index(date)]
        gv,gm,gqa=gpp({'Gpp_500m':raw[0],'Psn_QC_500m':raw[1]});prov=[];obs=None
        if bid in evraw:
            native,prov,affine,crs=evraw[bid]
            if not np.allclose(list(affine)[:6],block['reference_affine'],rtol=0,atol=1e-6):raise ValueError('EVI native repair geometry changed')
            start,end,days=period(item);ev,em,eqa=evi(native,start,end);obs=observation_doy(native['sur_refl_day_of_year'],start,end)[0]
        else:
            ev=np.full(block['shape'],np.nan);em=np.zeros(block['shape'],bool);eqa=None
        both=em&gm;gend=min(dt.date.fromisoformat(date)+dt.timedelta(days=7),dt.date(2014,12,31))
        if obs is not None:both&=obs<=gend.timetuple().tm_yday
        frame=pd.DataFrame({'group_index':ids})
        for prefix,value,valid,doy,w in [('evi',ev,em,obs,ew),('gpp',gv,gm,None,gw),('joint_evi',ev,both,obs,jw),('joint_gpp',gv,both,None,jw)]:
            if len(ids):
                for name,v in moments(value,valid,w,ids,target,doy).items():frame[prefix+'_'+name]=v
        for prefix,w,present in [('evi',ew,item is not None),('gpp',gw,True)]:
            frame[prefix+'_source_present_area_m2']=w.groupby('group_index').area_m2.sum().reindex(ids,fill_value=0).to_numpy() if present else 0.
        path=STATE/'ecology_blocks'/date/(bid+'.parquet');path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.parquet.part')
        frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
        proof={'identity':identity({'revision':REVISION,'block':bid,'date':date,'D3_item':item['id'] if item else None}),
          'sha256':hash_file(path),'rows':len(frame),'block_id':bid,'date':date,'forest_map_year':2010,
          'source_GPP_native_batch':source['path'],'source_GPP_native_batch_sha256':source['sha256'],
          'GEE_image_id':source['source_ids'][source['dates'].index(date)],'GPP_QA':gqa,'EVI_QA':eqa,'EVI_assets':prov,
          'PC_weights_sha256':ep['sha256'],'GEE_weights_sha256':gp['sha256'],'joint_weights_sha256':jp['sha256'],
          'native_GEE_batch_payload_accounted_in':'quality_control/gpp_repair_2014/native_batches; shared across dates, do not sum repeatedly',
          'EVI_network_payload_bytes':sum(a['network_payload_bytes'] for a in prov),'processing_complete':True,
          'common_support':'Exact corresponding-footprint intersection; audited micrometre coordinate slivers excluded, no raster resampling.'}
        save_json(path.with_suffix('.json'),proof);done.append((path,proof))
        print('GPP_REPAIR_ECOLOGY_BLOCK',date,bid,len(frame),flush=True)
    return done

def main():
    global SOURCE_INDEX,PLAN,REVISION
    with process_lock(STATE/'.ecology-writer.lock',timeout=1):
        while not (STATE/'weights_complete.json').exists():time.sleep(20)
        gate=json.loads((STATE/'weights_complete.json').read_text())
        if gate['status']!='PASS' or gate['geometry_code_sha256']!=hash_file(ROOT/'scripts/data_acquisition/stage1c_gpp_repair_weights.py'):raise ValueError('Repair geometry gate missing')
        PLAN=json.loads((STATE/'native_plan.json').read_text());map_support(2010)
        REVISION=identity({'driver':hash_file(__file__),'native_plan':hash_file(STATE/'native_plan.json'),'QA':QC_SHA,
          'common_geometry':gate['geometry_code_sha256'],'scientific_moments':'stage1c_modis.moments/combine unchanged',
          'group_registry':hash_file(META/'final_dataset_v1/forest_group_registry.parquet')})
        catalog=source_by_tile('D3',{'region_id':'national_frozen_stage1c','bbox':__import__('stage1c_native_support').build_plan()['bbox']},2014)
        for record in PLAN['calendar']:
            date=record['date'];destination=BASE/'ecological_timeseries/year=2014'/(date+'.parquet')
            receipt=BASE/'quality_control/modis/date_receipts'/(date+'.json')
            if receipt.exists():
                prior=json.loads(receipt.read_text())
                if prior['revision']!=REVISION or hash_file(destination)!=prior['sha256']:raise ValueError('2014 final repair partition changed')
                continue
            while True:
                SOURCE_INDEX={}
                for path in (STATE/'native_batches').glob('*.json'):
                    proof=json.loads(path.read_text())
                    for d in proof['dates']:
                        key=(proof['block_id'],d)
                        if key in SOURCE_INDEX:raise ValueError('Duplicate native GPP repair coverage')
                        SOURCE_INDEX[key]=proof
                missing=[b['block_id'] for b in PLAN['blocks'] if (b['block_id'],date) not in SOURCE_INDEX]
                if not missing:break
                save_json(STATE/'ecology_progress.json',{'date':date,'status':'WAITING_FOR_REQUIRED_NATIVE_BATCHES','missing_blocks':missing})
                time.sleep(20)
            cached_budget();tiles={}
            for block in PLAN['blocks']:tiles.setdefault((block['h'],block['v']),[]).append(block)
            jobs=[(blocks,date,catalog.get((date,*tile))) for tile,blocks in tiles.items()];results=[]
            with concurrent.futures.ProcessPoolExecutor(max_workers=4,mp_context=multiprocessing.get_context('fork'),initializer=worker_session) as pool:
                for result in pool.map(process_tile,jobs):results.extend(result)
            results.sort(key=lambda pair:pair[1]['block_id']);frame=combine([p for p,_ in results],2010,date)
            if len(frame)!=len(groups()):raise ValueError('Incomplete repaired forest-group calendar')
            frame['gpp_distribution']='GEE MODIS/061/MOD17A2HGF';frame['gpp_source_repair_revision']=REVISION
            frame['joint_coordinate_precision_support_policy']='Intersect corresponding PC/GEE native pixel footprints; excluded slivers explicitly bounded in geometry audit'
            destination.parent.mkdir(parents=True,exist_ok=True);tmp=destination.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,destination)
            proof={'date':date,'revision':REVISION,'sha256':hash_file(destination),'rows':len(frame),'processing_calendar_complete':True,
              'source_repair_scope':'Uniform whole calendar year 2014; same MOD17A2HGF.061 product; unchanged strict QA',
              'blocks':[{'block_id':p['block_id'],'identity':p['identity'],'sha256':p['sha256']} for _,p in results],
              'source_GEE_plan_sha256':hash_file(STATE/'native_plan.json'),'common_geometry_gate':gate,
              'EVI_network_payload_bytes':sum(p['EVI_network_payload_bytes'] for _,p in results),'producer_batch_equivalence_to_PC':False}
            save_json(STATE/'date_receipts'/(date+'.json'),proof);save_json(receipt,proof)
            print('GPP_REPAIR_NATIONAL_DATE_VERIFIED',date,len(frame),flush=True)
        save_json(STATE/'ecology_complete.json',{'status':'PROCESSING_COMPLETE_PENDING_NATIONAL_QA','dates':46,'revision':REVISION,'rows':len(groups())*46})

if __name__=='__main__':main()
