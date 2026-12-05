"""Native COG access with counted HTTP payload, bounded concurrency, no raw archive.

The loopback bridge lets GDAL request native COG ranges while requests handles
the existing local proxy and short-lived signatures. Credentials never enter
paths, logs, or provenance. Payload counts exclude HTTP/TLS/proxy overhead.
"""
import concurrent.futures,hashlib,json,threading,time,uuid
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import numpy as np,rasterio
from affine import Affine
from rasterio.windows import Window
from common import *
from download_stac import signed_url,window_for_bbox,ASSETS,_SAS_CACHE

class RangeBridge:
    def __init__(self):
        self.routes={};self.lock=threading.Lock();parent=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_HEAD(self):self.transfer(True)
            def do_GET(self):self.transfer(False)
            def transfer(self,head):
                route=parent.routes.get(self.path)
                if route is None:self.send_error(404);return
                try:
                    requested='bytes=0-0' if head else self.headers.get('Range')
                    if not requested:raise ValueError('Non-range COG request refused')
                    headers={'Range':requested,'Accept-Encoding':'identity'}
                    for attempt in range(3):
                        response=request('GET',signed_url(route['href']),headers=headers,stream=True)
                        if response.status_code==403 and attempt<2:
                            response.close();_SAS_CACHE.clear();continue
                        response.raise_for_status();break
                    if response.status_code!=206:response.close();raise ValueError('Source did not honor Range')
                    content=response.content;rh=response.headers;response.close()
                    with parent.lock:
                        route['network_payload_bytes']+=len(content);route['range_requests']+=1
                        route['source_etag']=rh.get('ETag');route['source_full_bytes']=int(rh['Content-Range'].split('/')[-1])
                    self.send_response(200 if head else 206)
                    self.send_header('Content-Length',str(route['source_full_bytes']) if head else str(len(content)))
                    self.send_header('Content-Type','image/tiff');self.send_header('Accept-Ranges','bytes')
                    if not head:self.send_header('Content-Range',rh['Content-Range'])
                    self.end_headers()
                    if not head:self.wfile.write(content)
                except Exception as exc:
                    route['error']=safe_error(exc)
                    try:self.send_error(502,'Source range access failed')
                    except (BrokenPipeError,ConnectionResetError):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def add(self,href):
        key='/'+uuid.uuid4().hex+'.tif';record=dict(href=href,network_payload_bytes=0,range_requests=0)
        self.routes[key]=record;return f'http://127.0.0.1:{self.server.server_port}'+key,record
    def close(self):self.server.shutdown();self.server.server_close()

def window_key(dataset,item,asset,window):
    identity=dict(dataset=dataset,collection=item['collection'],item=item['id'],asset=asset,window=list(window.flatten()),transform=item['properties']['proj:transform'],crs=item['properties']['proj:wkt2'])
    return hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()

def get_window(item,bbox):
    p=item['properties'];h,w=p['proj:shape']
    return window_for_bbox(Affine(*p['proj:transform']),p['proj:wkt2'],bbox,w,h)

def local_asset(dataset,item,asset,window):
    base=RAW/REGISTRY[dataset]['output']/item['id']
    candidates=[base/(asset+'.tif'),RAW/'representative_samples'/window_key(dataset,item,asset,window)/(asset+'.tif')]
    for path in candidates:
        side=path.with_suffix('.tif.verified.json')
        if not side.exists():continue
        p=json.loads(side.read_text(encoding='utf-8'))
        if p.get('source_item')!=item['id'] or p.get('source_asset')!=asset or p.get('native_window')!=list(window.flatten()):continue
        if path.exists() and path.stat().st_size==p['actual_bytes'] and hash_file(path)==p['sha256']:return path,p
    return None,None

def read_asset(bridge,dataset,item,key,win,force_remote=False):
    path,proof=local_asset(dataset,item,key,win) if not force_remote else (None,None)
    native=Affine(*item['properties']['proj:transform']);expected=native*Affine.translation(win.col_off,win.row_off)
    if path:
        with rasterio.open(path) as src:
            data=src.read(1);transform=src.transform;crs=src.crs;nodata=src.nodata;scale=src.scales[0]
        record=dict(source_mode='verified_existing_native_window',source_path=str(path),source_sha256=proof['sha256'],source_etag=proof.get('source_etag'),network_payload_bytes=0,range_requests=0)
    else:
        url,metric=bridge.add(item['assets'][key]['href'])
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_PROXY='',GDAL_HTTP_TIMEOUT=120,GDAL_HTTP_MAX_RETRY=2,GDAL_HTTP_RETRY_DELAY=2,VSI_CACHE=False):
            with rasterio.open(url) as src:
                if not np.allclose(list(src.transform)[:6],list(native)[:6],rtol=0,atol=1e-7):raise ValueError('Native transform differs from source manifest')
                data=src.read(1,window=win);transform=src.window_transform(win);crs=src.crs;nodata=src.nodata;scale=src.scales[0]
        if metric.get('error'):raise RuntimeError(metric['error'])
        record={k:v for k,v in metric.items() if k!='href'}|dict(source_mode='signed_COG_native_range_stream')
    if not np.allclose(list(transform)[:6],list(expected)[:6],rtol=0,atol=1e-7):raise ValueError('Window affine mismatch')
    if data.shape!=(int(win.height),int(win.width)):raise ValueError('Window shape mismatch')
    record.update(dataset=dataset,product_version=item['collection'],source_item=item['id'],source_asset=key,source_url=item['assets'][key]['href'],source_catalog_period_start=item['properties'].get('start_datetime'),source_catalog_period_end=item['properties'].get('end_datetime'),native_window=list(win.flatten()),native_affine=list(transform)[:6],source_native_affine=list(native)[:6],native_crs=str(crs),shape=list(data.shape),raw_dtype=str(data.dtype),raw_nodata=nodata,source_scale_metadata=scale,stac_band_metadata=item['assets'][key].get('raster:bands'),raw_array_sha256=hashlib.sha256(data.tobytes()).hexdigest(),publisher_checksum=None,publisher_checksum_status='not supplied in STAC; ETag not assumed to be a checksum',window_key=window_key(dataset,item,key,win))
    return key,data,record,transform,crs

def read_item(dataset,item,bbox=None,window=None,force_remote=False):
    if dataset in ['D3','D4'] and (item['properties'].get('platform')!='terra' or '.061.' not in item['id']):raise ValueError('Wrong product/platform/version')
    win=window or get_window(item,bbox);bridge=RangeBridge()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(read_asset,bridge,dataset,item,k,win,force_remote) for k in ASSETS[dataset]]
            result=[f.result() for f in futures]
        af=result[0][3];crs=result[0][4]
        for _,_,_,a,c in result:
            if c!=crs or not np.allclose(list(a),list(af),rtol=0,atol=1e-7):raise ValueError('Assets do not share the same native geometry')
        return {k:a for k,a,_,_,_ in result},[p for _,_,p,_,_ in result],af,crs
    finally:bridge.close()

def discover_year(dataset,region,year):
    path=META/'stac_continuous'/dataset/region['region_id']/f'{year}.json'
    if path.exists():return json.loads(path.read_text())['features']
    base='https://planetarycomputer.microsoft.com/api/stac/v1/search';url=base
    query=dict(collections=[REGISTRY[dataset]['collection']],bbox=region['bbox'],datetime=f'{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z',limit=1000)
    if dataset!='D8':query['query']={'platform':{'eq':'terra'}}
    method='POST';items=[];seen=set()
    while True:
        page=get_json(url,method=method,payload=query if method=='POST' else None)
        for item in page.get('features',[]):
            if item['id'] not in seen:items.append(item);seen.add(item['id'])
        next_link=next((x for x in page.get('links',[]) if x['rel']=='next'),None)
        if not next_link:break
        url=next_link['href'];method=next_link.get('method','GET');query=next_link.get('body')
    items.sort(key=lambda x:(x['properties'].get('start_datetime') or x['properties'].get('datetime'),x['id']))
    save_json(path,dict(features=items,discovered_utc=now(),pagination_complete=True,region=region['region_id'],year=year,dataset=dataset))
    return items
