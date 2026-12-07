"""Use Stage 1B native readers with a Linux-safe counted Range HTTP bridge.

GDAL can cancel speculative local HTTP reads after receiving enough blocks.
Such a local client disconnect is not a corrupt remote source response. Remote
HTTP failures remain fatal; native array geometry/hash validation is unchanged.
"""
import concurrent.futures,threading,uuid,os,time,requests,hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import numpy as np
from common import request,safe_error,hash_file,HTTP_SESSION
from download_stac import signed_url,ASSETS,_SAS_CACHE
from stage1c_signing_client import signed_url,invalidate as invalidate_signature,SigningError
from stream_stac import read_asset,get_window
SIGN_LOCK=threading.Lock()
from stage1c_throttle import install_catalogue_transport
install_catalogue_transport()

def fetch_range(href,requested):
    from stage1c_throttle import slot,rate,event,status_of,reduce_limit,backoff,control
    proxy=os.environ.get('FOREST_COG_PROXY');last_error=None
    routes=[('verified_server_forward',{'http':proxy,'https':proxy}),('direct_fallback',None)] if proxy else [('direct',None)]
    mode=control().get('pc_route_mode','forward')
    if proxy and (mode=='direct' or mode=='compare' and hashlib.sha256((href+requested).encode()).digest()[0]%2==0):
        routes=[('direct_production',None),('verified_server_forward_fallback',{'http':proxy,'https':proxy})]
    for route_name,route in routes:
      for attempt in range(3):
        # Always release the pooled socket, including HTTP errors and a timeout
        # while consuming a streamed body. Otherwise pool_block=True can wait
        # indefinitely after enough failed reads.
        started=time.monotonic();refresh=False;operation='signature_ipc'
        try:
          with SIGN_LOCK:url=signed_url(href)
          operation='resource_queue'
          with slot('pc'):
           rate('pc');started=time.monotonic();operation='range'
           with HTTP_SESSION.get(url,headers={'Range':requested,'Accept-Encoding':'identity'},stream=True,proxies=route,timeout=(10,30)) as response:
            if response.status_code==403 and attempt<1:
                event('pc','range',route_name,time.monotonic()-started,False,403,attempt);refresh=True
                # Exit both HTTP response and global Range lease before IPC.
            if refresh:pass
            else:
                response.raise_for_status()
                if response.status_code!=206:raise ValueError('Source did not honor Range')
                deadline=time.monotonic()+40;chunks=[]
                for chunk in response.iter_content(65536):
                    if time.monotonic()>deadline:raise requests.Timeout('Native source range body exceeded bounded wall time')
                    chunks.append(chunk)
                body=b''.join(chunks);headers=dict(response.headers);headers['X-Forest-Network-Route']=route_name
           if not refresh:event('pc','range',route_name,time.monotonic()-started,True,206,attempt,len(body))
          if refresh:
            invalidate_signature(href);continue
        except (requests.RequestException,SigningError,OSError) as exc:
            status=status_of(exc);event('pc',operation,route_name,time.monotonic()-started,False,status,attempt,
                error_type=type(exc).__name__,error=safe_error(exc))
            if status==429:reduce_limit('pc','HTTP 429')
            last_error=exc
            if attempt<2 and status in [0,408,429,500,502,503,504]:
                backoff(attempt,getattr(getattr(exc,'response',None),'headers',{}).get('Retry-After'));continue
            break
        declared=headers.get('Content-Range','')
        bounds,total=declared.removeprefix('bytes ').split('/');start,end=map(int,bounds.split('-'));total=int(total)
        want_start,want_end=requested.removeprefix('bytes=').split('-')
        if start!=int(want_start) or (want_end and end!=min(int(want_end),total-1)) or len(body)!=end-start+1:
            raise ValueError('Source HTTP range does not match requested bytes')
        return body,headers,total
    if last_error is not None:raise last_error
    raise RuntimeError('Signed source URL refresh exhausted')

class ServerRangeBridge:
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
                    body,headers,total=fetch_range(route['href'],requested)
                    declared=headers.get('Content-Range','')
                    with parent.lock:
                        route['network_payload_bytes']+=len(body);route['range_requests']+=1
                        route['source_etag']=headers.get('ETag');route['source_full_bytes']=int(total)
                        selected_route=headers.get('X-Forest-Network-Route','unknown')
                        route.setdefault('network_route_requests',{})[selected_route]=route.get('network_route_requests',{}).get(selected_route,0)+1
                    try:
                        self.send_response(200 if head else 206)
                        self.send_header('Content-Length',str(total) if head else str(len(body)))
                        self.send_header('Content-Type','image/tiff');self.send_header('Accept-Ranges','bytes')
                        if not head:self.send_header('Content-Range',declared)
                        self.end_headers()
                        if not head:self.wfile.write(body)
                    except (BrokenPipeError,ConnectionResetError):
                        with parent.lock:route['local_client_cancelled_responses']+=1
                except Exception as exc:
                    route['error']=safe_error(exc)
                    try:self.send_error(502,'Remote source range failed')
                    except (BrokenPipeError,ConnectionResetError):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def add(self,href):
        key='/'+uuid.uuid4().hex+'.tif'
        record={'href':href,'network_payload_bytes':0,'range_requests':0,'local_client_cancelled_responses':0}
        self.routes[key]=record
        return f'http://127.0.0.1:{self.server.server_port}'+key,record
    def close(self):self.server.shutdown();self.server.server_close()

ThreadRangeBridge=ServerRangeBridge  # retained implementation history
from stage1c_process_bridge import ProcessRangeBridge as ServerRangeBridge

def read_item(dataset,item,bbox=None,window=None,force_remote=False):
    if dataset in ['D3','D4'] and (item['properties'].get('platform')!='terra' or '.061.' not in item['id']):raise ValueError('Wrong source product')
    win=window or get_window(item,bbox);bridge=ServerRangeBridge()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(lambda key:read_asset(bridge,dataset,item,key,win,force_remote),ASSETS[dataset]))
        af=result[0][3];crs=result[0][4]
        for _,_,proof,a,c in result:
            if c!=crs or not np.allclose(list(a),list(af),rtol=0,atol=1e-7):raise ValueError('Native assets differ')
            proof['transport_code_sha256']=hash_file(__file__)
        return {k:a for k,a,_,_,_ in result},[p for _,_,p,_,_ in result],af,crs
    finally:bridge.close()
