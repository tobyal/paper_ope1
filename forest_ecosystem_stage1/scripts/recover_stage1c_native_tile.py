"""Bounded recovery of the actual failed tile, retaining verified native windows."""
import datetime as dt,json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import rasterio,numpy as np
from common import ROOT,RAW,META,REPORT,save_json,hash_file,safe_error
from stage1c_native_support import BASE,build_plan
import stage1c_stream
from stage1c_blockset_reader import read_blockset
from stream_stac import window_key
from rasterio.windows import Window

original=stage1c_stream.fetch_range
def traced(href,requested):
    label=href.split('/')[-1];start=time.monotonic();print('RANGE_START',label,requested,flush=True)
    try:
        result=original(href,requested);print('RANGE_DONE',label,requested,len(result[0]),round(time.monotonic()-start,3),flush=True);return result
    except Exception as exc:print('RANGE_FAILED',label,requested,safe_error(exc),flush=True);raise
stage1c_stream.fetch_range=traced

plan=build_plan();date='2003-01-01';blocks=[]
for b in plan['blocks']:
    if (b['h'],b['v'])!=(25,3):continue
    if not (BASE/'quality_control/modis/block_checkpoints/year=2003'/date/(b['block_id']+'.json')).exists():blocks.append(b)
for dataset in ['D3','D4']:
    catalog=json.loads((META/f'stac_continuous/{dataset}/national_frozen_stage1c/2003.json').read_text())['features']
    candidates=[i for i in catalog if i['properties']['start_datetime'][:10]==date and '.h25v03.' in i['id'] and i['properties'].get('platform')=='terra']
    item=max(candidates,key=lambda i:i['id'].split('.')[-1]);print('RECOVERY_SOURCE',dataset,item['id'],len(blocks),flush=True)
    output=read_blockset(dataset,item,blocks)
    for b in blocks:
        raw,proofs,af,crs=output[b['block_id']]
        for proof in proofs:
            key=proof['source_asset'];cache=RAW/'representative_samples'/window_key(dataset,item,key,Window(*b['window']))/(key+'.tif')
            if cache.exists():
                prior=json.loads(cache.with_suffix('.tif.verified.json').read_text())
                if hash_file(cache)!=prior['sha256']:raise ValueError('Existing cache integrity differs')
                continue
            cache.parent.mkdir(parents=True,exist_ok=True);temp=cache.with_suffix('.tif.part')
            with rasterio.open(temp,'w',driver='GTiff',width=raw[key].shape[1],height=raw[key].shape[0],count=1,dtype=raw[key].dtype,crs=crs,transform=af,compress='deflate') as dst:dst.write(raw[key],1)
            with rasterio.open(temp) as verify:
                if not np.array_equal(verify.read(1),raw[key]):raise ValueError('Recovery raw values changed')
            os.replace(temp,cache)
            save_json(cache.with_suffix('.tif.verified.json'),proof|{'path':str(cache),'actual_bytes':cache.stat().st_size,'sha256':hash_file(cache),
              'temporary_cache':True,'created_by':'Stage1C failed-tile recovery','cleanup_eligible_only_after_verified_structured_publication':True})
        print('RECOVERED_NATIVE_WINDOW',dataset,b['block_id'],flush=True)
