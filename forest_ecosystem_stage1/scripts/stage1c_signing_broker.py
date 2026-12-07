"""One in-memory expiring PC SAS cache shared by all native readers."""
import argparse,datetime as dt,hashlib,json,os,socketserver,stat,sys,threading,time
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit,parse_qs,urlencode
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,save_json,safe_error,process_lock
from download_stac import _SAS_CACHE
from stage1c_signing_client import FOLDER,SOCKET
from stage1c_throttle import install_catalogue_transport
LOCK=threading.Lock();COUNTERS={'client_sign_calls':0,'upstream_cache_misses':0,'cache_invalidations':0,'stale_invalidation_ignored':0}
CONDITION=threading.Condition(LOCK);INFLIGHT=set();FAILURES={}

def fetch_signature(href):
    # common.request already provides exactly three bounded metadata attempts.
    # Avoid get_json's additional outer retry layer.
    import common
    with common.request('GET','https://planetarycomputer.microsoft.com/api/sas/v1/sign?'+urlencode({'href':href})) as response:
        response.raise_for_status();signed=response.json()['href']
    p=urlsplit(href);s=urlsplit(signed);parts=parse_qs(s.query)
    if (p.scheme,p.netloc,p.path)!=(s.scheme,s.netloc,s.path) or parts.get('sr')!=['c'] or not parts.get('se'):
        raise ValueError('Signature endpoint changed source identity or scope')
    expires=dt.datetime.fromisoformat(parts['se'][0].replace('Z','+00:00'))
    if expires<=dt.datetime.now(dt.timezone.utc):raise ValueError('Signature endpoint returned expired credentials')
    return s.query,expires

def cached_signature(href):
    parsed=urlsplit(href);key=(parsed.netloc,parsed.path.split('/')[1]);deadline=time.monotonic()+110
    with CONDITION:
        COUNTERS['client_sign_calls']+=1
        while True:
            old=_SAS_CACHE.get(key)
            if old and old[1]>dt.datetime.now(dt.timezone.utc):return urlunsplit((parsed.scheme,parsed.netloc,parsed.path,old[0],''))
            failure=FAILURES.get(key)
            if failure and failure[0]>time.monotonic():raise RuntimeError(failure[1])
            if key not in INFLIGHT:
                INFLIGHT.add(key);COUNTERS['upstream_cache_misses']+=1;break
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError('Shared signature refresh exceeded bounded wait')
            CONDITION.wait(remaining)
    # No cache lock is held while waiting for any network/limiter resource.
    try:
        signature=fetch_signature(href)
        with CONDITION:
            _SAS_CACHE[key]=signature;FAILURES.pop(key,None)
        return urlunsplit((parsed.scheme,parsed.netloc,parsed.path,signature[0],''))
    except Exception as exc:
        with CONDITION:FAILURES[key]=(time.monotonic()+5,safe_error(exc))
        raise
    finally:
        with CONDITION:INFLIGHT.discard(key);CONDITION.notify_all()

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(90)
        try:
            request=json.loads(self.rfile.readline(65536));action=request.get('action');href=request.get('href','');parsed=urlsplit(href)
            if action!='stats' and (not parsed.hostname or not parsed.hostname.endswith('.blob.core.windows.net') or parsed.query):raise ValueError('Only unsigned public Azure source assets are accepted')
            if action=='sign':reply={'url':cached_signature(href)}
            elif action=='stats':
                with LOCK:reply=COUNTERS|{'cached_containers':len(_SAS_CACHE),'refreshes_inflight':len(INFLIGHT),'credentials_persisted_to_disk':False}
            elif action=='invalidate':
                with LOCK:
                    key=(parsed.netloc,parsed.path.split('/')[1]);old=_SAS_CACHE.get(key);fingerprint=request.get('signature_fingerprint')
                    # An old request's 403 must not evict a freshly renewed token.
                    matches=old and fingerprint==hashlib.sha256(old[0].encode()).hexdigest()
                    expired=old and old[1]<=dt.datetime.now(dt.timezone.utc)
                    if matches or expired:
                        _SAS_CACHE.pop(key,None);COUNTERS['cache_invalidations']+=1
                    else:COUNTERS['stale_invalidation_ignored']+=1
                    reply={'ok':True}
            else:raise ValueError('Unknown private signing command')
        except Exception as exc:reply={'error':safe_error(exc)}
        try:self.wfile.write((json.dumps(reply)+'\n').encode())
        except (BrokenPipeError,ConnectionResetError,TimeoutError):pass

class Server(socketserver.ThreadingUnixStreamServer):
    request_queue_size=128
    daemon_threads=True

def serve(server,previous=None):
    save_json(META/'performance/signing_broker.json',{'pid':os.getpid(),'socket':str(SOCKET),'directory_mode':'0700','socket_mode':'0600',
        'credentials_persisted_to_disk':False,'refresh_policy':'Reuse container-scoped token until actual expiry; invalidate on actual HTTP 403',
        'previous_broker_stats':previous,'cached_container_count':len(_SAS_CACHE)})
    print('PRIVATE_PC_SIGNING_BROKER_READY',flush=True);server.serve_forever()

def main(replace=False):
    FOLDER.mkdir(parents=True,exist_ok=True,mode=0o700)
    if FOLDER.stat().st_uid!=os.getuid():raise ValueError('Private broker directory belongs to another user')
    os.chmod(FOLDER,0o700);install_catalogue_transport()
    if replace:
        import psutil
        from stage1c_signing_client import command
        with process_lock(META/'performance/.signing-handoff-v2.lock',timeout=1):
            old=psutil.Process(json.loads((META/'performance/signing_broker.json').read_text())['pid'])
            if Path(old.cwd())!=ROOT or not any(Path(a).name=='stage1c_signing_broker.py' for a in old.cmdline()):raise ValueError('Unexpected previous broker process')
            # Transfer the current valid signature through private IPC into RAM.
            # No token file or renewed remote signature is needed for this handoff.
            previous=command({'action':'stats'})
            items=json.loads((META/'stac_continuous/D3/national_frozen_stage1c/2003.json').read_text())['features']
            parsed=urlsplit(command({'action':'sign','href':items[0]['assets']['sur_refl_b01']['href']})['url']);parts=parse_qs(parsed.query)
            if parts.get('sr')!=['c'] or not parts.get('se'):raise ValueError('Unexpected signature scope')
            _SAS_CACHE[(parsed.netloc,parsed.path.split('/')[1])]=(parsed.query,dt.datetime.fromisoformat(parts['se'][0].replace('Z','+00:00')))
            staging=SOCKET.with_name(SOCKET.name+'.replacement-'+str(os.getpid()))
            server=Server(str(staging),Handler)
            try:
                os.chmod(staging,0o600);os.replace(staging,SOCKET)
                old.terminate();old.wait(timeout=5)
            except Exception:
                server.server_close();raise
        with server,process_lock(META/'performance/.signing-broker.lock',timeout=5):serve(server,previous)
        return
    with process_lock(META/'performance/.signing-broker.lock',timeout=1):
        if SOCKET.exists():
            if not stat.S_ISSOCK(SOCKET.stat().st_mode) or SOCKET.stat().st_uid!=os.getuid():raise ValueError('Unexpected private socket path')
            SOCKET.unlink()
        with Server(str(SOCKET),Handler) as server:
            os.chmod(SOCKET,0o600);server.daemon_threads=True
            serve(server)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--replace-running',action='store_true');main(parser.parse_args().replace_running)
