"""Open each native COG asset once for disjoint required windows of one tile/date."""
import concurrent.futures,hashlib,json
import numpy as np,rasterio
from affine import Affine
from rasterio.windows import Window
from common import hash_file
from download_stac import ASSETS
from stage1c_stream import ServerRangeBridge
from stream_stac import window_key,local_asset

def read_asset_set(bridge,dataset,item,key,blocks):
    native=Affine(*item['properties']['proj:transform']);remote=[];output={}
    for b in blocks:
        win=Window(*b['window']);path,proof=local_asset(dataset,item,key,win)
        if path:
            with rasterio.open(path) as src:output[b['block_id']]=(src.read(1),src.window_transform(Window(0,0,src.width,src.height)),src.crs,src.nodata,src.scales[0])
        else:remote.append(b)
    metric={'network_payload_bytes':0,'range_requests':0}
    if remote:
        url,metric=bridge.add(item['assets'][key]['href'])
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_PROXY='',GDAL_HTTP_TIMEOUT=120,GDAL_HTTP_MAX_RETRY=2,GDAL_HTTP_RETRY_DELAY=2,VSI_CACHE=False):
            with rasterio.open(url) as src:
                if not np.allclose(list(src.transform)[:6],list(native)[:6],rtol=0,atol=1e-7):raise ValueError('COG native affine changed')
                for b in remote:
                    win=Window(*b['window']);a=src.read(1,window=win)
                    output[b['block_id']]=(a,src.window_transform(win),src.crs,src.nodata,src.scales[0])
        if metric.get('error'):raise RuntimeError(metric['error'])
    transfer_id=hashlib.sha256(json.dumps({'item':item['id'],'asset':key,'windows':[b['window'] for b in blocks]},sort_keys=True).encode()).hexdigest()
    results={}
    for index,b in enumerate(blocks):
        raw,af,crs,nodata,scale=output[b['block_id']];win=Window(*b['window']);expected=native*Affine.translation(win.col_off,win.row_off)
        if raw.shape!=tuple(b['shape']) or not np.allclose(list(af)[:6],list(expected)[:6],rtol=0,atol=1e-7):raise ValueError('Native block-set geometry changed')
        proof={k:v for k,v in metric.items() if k!='href'}
        proof.update(dataset=dataset,product_version=item['collection'],source_item=item['id'],source_asset=key,source_url=item['assets'][key]['href'],
           source_catalog_period_start=item['properties'].get('start_datetime'),source_catalog_period_end=item['properties'].get('end_datetime'),
           native_window=list(win.flatten()),native_affine=list(af)[:6],source_native_affine=list(native)[:6],native_crs=str(crs),shape=list(raw.shape),
           raw_dtype=str(raw.dtype),raw_nodata=nodata,source_scale_metadata=scale,stac_band_metadata=item['assets'][key].get('raster:bands'),
           raw_array_sha256=hashlib.sha256(raw.tobytes()).hexdigest(),window_key=window_key(dataset,item,key,win),
           publisher_checksum_status='not supplied in STAC; ETag not assumed checksum',source_mode='shared_COG_handle_disjoint_native_windows',
           transport_code_sha256=hash_file(__file__),shared_transfer_id=transfer_id,
           shared_transfer_network_payload_bytes=metric['network_payload_bytes'],network_payload_bytes=metric['network_payload_bytes'] if index==0 else 0,
           network_accounting='Shared asset transfer allocated once to first block; other blocks retain shared_transfer_id and actual native array SHA.')
        results[b['block_id']]=(key,raw,proof,af,crs)
    return results

def read_blockset(dataset,item,blocks):
    if not blocks:return {}
    bridge=ServerRangeBridge()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            assets=list(pool.map(lambda key:read_asset_set(bridge,dataset,item,key,blocks),ASSETS[dataset]))
        output={}
        for b in blocks:
            rows=[a[b['block_id']] for a in assets];af=rows[0][3];crs=rows[0][4]
            if any(a[4]!=crs or not np.allclose(list(a[3]),list(af),rtol=0,atol=1e-7) for a in rows):raise ValueError('Native assets do not share geometry')
            output[b['block_id']]=({k:raw for k,raw,_,_,_ in rows},[p for _,_,p,_,_ in rows],af,crs)
        return output
    finally:bridge.close()
