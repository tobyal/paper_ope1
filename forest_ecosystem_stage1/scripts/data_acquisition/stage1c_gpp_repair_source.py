"""Uniform official MOD17A2HGF.061 2014 repair, bounded native exports only."""
import argparse,datetime as dt,hashlib,json,os,time
from pathlib import Path
import ee,numpy as np
from affine import Affine
from rasterio.io import MemoryFile
from common import ROOT,META,REPORT,save_json,hash_file,process_lock,now,safe_error
from server_gee import initialize,download_native
from stage1c_native_support import BASE,STATE as WEIGHTS,build_plan,identity
from stage1c_climate import budget
from native_quality_control import gpp,QC_SHA

STATE=BASE/'quality_control/gpp_repair_2014'
COLLECTION='MODIS/061/MOD17A2HGF'

def prepare():
    STATE.mkdir(parents=True,exist_ok=True)
    evidence=json.loads((META/'final_dataset_v1/D4_source_repair_preparation.json').read_text())
    if not evidence['QA_unchanged'] or len(evidence['control_windows'])!=10:raise ValueError('Source repair evidence incomplete')
    dates=[]
    for record in evidence['official_2014_image_calendar']:
        source_id=record['image_id']
        full_id=source_id if source_id.startswith(COLLECTION+'/') else COLLECTION+'/'+source_id
        if '/' in source_id and not source_id.startswith(COLLECTION+'/'):raise ValueError('Unexpected source collection')
        dates.append(record|{'image_id':full_id,'original_image_id_property':source_id})
    expected=[str(dt.date(2014,1,1)+dt.timedelta(days=i)) for i in range(0,365,8)]
    if [x['date'] for x in dates]!=expected:raise ValueError('Incomplete 2014 source calendar')
    initialize();ee.data.setDefaultWorkloadTag('forest-stage1c-gpp-repair-2014')
    source=ee.Image(dates[0]['image_id'])
    actual=ee.Dictionary({'projection':source.select('Gpp').projection(),'id':source.id(),'band_names':source.bandNames()}).getInfo()
    projection=actual['projection']
    if projection['crs']!='SR-ORG:6974':raise ValueError('Unexpected GPP native CRS')
    for item in dates:
        if item['projection']!=projection:raise ValueError('GPP calendar native projection differs')
    native=Affine(*projection['transform']);original=build_plan();blocks=[]
    for b in original['blocks']:
        af=native*Affine.translation(b['h']*2400+b['window'][0],b['v']*2400+b['window'][1])
        ref=Affine(*b['affine']);h,w=b['shape'];corners=np.array([[0,0],[w,0],[0,h],[w,h]]).T
        delta=float(np.max(np.abs(np.asarray(af*corners)-np.asarray(ref*corners))))
        if delta>1e-4:raise ValueError('Native GPP correspondence exceeds documented coordinate precision')
        blocks.append(b|{'reference_affine':b['affine'],'affine':list(af)[:6],'PC_GEE_max_corner_difference_m':delta})
    plan={'collection':COLLECTION,'year':2014,'scope':'all 46 periods and all frozen national forest groups uniformly',
      'native_projection':projection,'blocks':blocks,'calendar':dates,'qa_sha256':QC_SHA,
      'grid_registry_sha256':original['grid_registry_sha256'],'forest_group_registry_sha256':original['forest_group_registry_sha256'],
      'export_unmask_sentinel':-9999,'export_dtype':'int32','source_scale_applied_here':False,
      'resampling':False,'max_dates_per_request':16,'max_uncompressed_request_bytes':32*1024**2,
      'concurrent_GEE_downloads_across_project':1,'batch_pause_seconds':2,
      'source_repair_evidence_sha256':hash_file(META/'final_dataset_v1/D4_source_repair_preparation.json')}
    path=STATE/'native_plan.json'
    if path.exists():
        old=json.loads(path.read_text())
        if old!=plan:raise ValueError('GPP repair native plan changed; existing data retained')
    else:save_json(path,plan)
    save_json(STATE/'authorization_check.json',{'checked_utc':now(),'existing_credentials_initialized':True,'actual_public_source_read':actual,
      'reauthentication_performed':False,'remaining_monthly_compute':'USER_CONFIRMED_AVAILABLE_NO_NUMERIC_AMOUNT_PROVIDED',
      'monitoring_403_blocks_downloads':False,'console_url':'https://console.cloud.google.com/earth-engine/configuration?project=myproject-516718&authuser=1'})
    return plan

def batches(plan):
    for index,b in enumerate(plan['blocks']):
        # First real required window is the user's initialization/download test.
        # It is retained and reused, never followed by an overlapping request.
        calendar=plan['calendar'];positions={row['date']:i for i,row in enumerate(calendar)};covered=set();ranges=[]
        for receipt in sorted((STATE/'native_batches').glob(b['block_id']+'_*.json')):
            proof=json.loads(receipt.read_text());indices=[positions[d] for d in proof['dates']]
            if covered.intersection(indices):raise ValueError('Overlapping GPP native batch checkpoints')
            covered.update(indices);ranges.append((indices[0],indices[-1]+1))
        pending=[i for i in range(46) if i not in covered]
        while pending:
            lo=pending.pop(0);hi=lo+1;maximum=1 if index==0 and lo==0 else 15
            while pending and pending[0]==hi and hi-lo<maximum:pending.pop(0);hi+=1
            ranges.append((lo,hi))
        for lo,hi in sorted(ranges):yield b,calendar[lo:hi]

def acquire(plan,block,calendar):
    key=block['block_id']+'_'+calendar[0]['date']+'_'+calendar[-1]['date']
    folder=STATE/'native_batches';path=folder/(key+'.npz');receipt=folder/(key+'.json')
    sig=identity({'plan':hash_file(STATE/'native_plan.json'),'block_id':block['block_id'],'dates':[x['date'] for x in calendar]})
    if receipt.exists():
        p=json.loads(receipt.read_text())
        if p['identity']!=sig or not path.exists() or hash_file(path)!=p['sha256']:raise ValueError('GPP native checkpoint changed')
        return p,False
    budget();start=time.monotonic();parts=[]
    for i,item in enumerate(calendar):
        parts.append(ee.Image(item['image_id']).select(['Gpp','Psn_QC']).rename([f'g{i:02d}',f'q{i:02d}']))
    image=ee.Image.cat(parts).toInt32().unmask(-9999,False);h,w=block['shape']
    if h*w*len(calendar)*2*4>=32*1024**2:raise ValueError('Native request exceeds bounded response budget')
    payload=download_native(image,{'name':'GPP2014_'+key,'crs':plan['native_projection']['crs'],
        'crs_transform':block['affine'],'dimensions':[w,h],'format':'GEO_TIFF'})
    with MemoryFile(payload) as mem:
        with mem.open() as src:
            if src.shape!=(h,w) or src.count!=2*len(calendar) or not np.allclose(list(src.transform)[:6],block['affine'],rtol=0,atol=1e-7):raise ValueError('Native GPP export geometry changed')
            raw=src.read().reshape(len(calendar),2,h,w)
    qa=[gpp({'Gpp_500m':x[0],'Psn_QC_500m':x[1]})[2] for x in raw]
    folder.mkdir(parents=True,exist_ok=True);temp=path.with_suffix('.npz.part')
    with temp.open('wb') as out:np.savez_compressed(out,raw=raw)
    with np.load(temp) as verify:
        if not np.array_equal(verify['raw'],raw):raise ValueError('GPP checkpoint round-trip failed')
    os.replace(temp,path)
    proof={'identity':sig,'sha256':hash_file(path),'path':str(path.relative_to(ROOT)),'block_id':block['block_id'],
      'dates':[x['date'] for x in calendar],'source_ids':[x['image_id'] for x in calendar],'shape':list(raw.shape),
      'native_affine':block['affine'],'native_projection':plan['native_projection'],'PC_GEE_max_corner_difference_m':block['PC_GEE_max_corner_difference_m'],
      'raw_arrays_sha256':[hashlib.sha256(x.tobytes()).hexdigest() for x in raw],'export_sha256':hashlib.sha256(payload).hexdigest(),
      'network_payload_bytes':len(payload),'elapsed_seconds':time.monotonic()-start,'downloaded_utc':now(),
      'strict_QA_sha256':QC_SHA,'strict_QA_statistics':qa,'no_resampling':True,'scale_applied':False,
      'masked_value_encoding':-9999,'raw_source_values_otherwise_unchanged':True,
      'producer_batch_equivalence_to_PC':'UNVERIFIED; explicitly versioned official-distribution repair'}
    save_json(receipt,proof);return proof,True

def main(limit=None):
    with process_lock(STATE/'.source-writer.lock',timeout=1):
        plan=prepare();new=0;verified=0;total=sum(1 for _ in batches(plan));errors=[]
        for block,calendar in batches(plan):
            try:p,created=acquire(plan,block,calendar)
            except Exception as exc:
                errors.append({'block_id':block['block_id'],'date':calendar[0]['date'],'error':safe_error(exc),'error_type':type(exc).__name__})
                save_json(STATE/'source_failures.json',{'status':'PARTIAL','failures':errors,'completed_data_preserved':True})
                # Actual quota/authorization errors stop GEE additions; monitoring-only
                # 403 is never used as a data-access gate.
                if len(errors)>=3 or any(s in str(exc).lower() for s in ['quota','permission','unauthenticated','403']):raise
                continue
            verified+=1;new+=int(created)
            save_json(STATE/'source_progress.json',{'status':'RUNNING','verified_batches':verified,'expected_batches':total,
              'new_batches_this_run':new,'latest_block':block['block_id'],'latest_dates':p['dates'],'failed_batches':len(errors)})
            if created:print('GPP_REPAIR_NATIVE_VERIFIED',block['block_id'],p['dates'][0],p['dates'][-1],p['network_payload_bytes'],'bytes',flush=True)
            if limit is not None and new>=limit:break
            if created:time.sleep(2)
        if verified==total and not errors:save_json(STATE/'source_complete.json',{'status':'NATIVE_SOURCES_VERIFIED','batches':total,'native_plan_sha256':hash_file(STATE/'native_plan.json')})
        elif limit:print('BOUNDED_GPP_BATCH_FINISHED',verified,total,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--max-new-batches',type=int);args=parser.parse_args();main(args.max_new_batches)
