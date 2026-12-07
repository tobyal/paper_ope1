"""Shared acquisition infrastructure. Original files and credentials are never overwritten."""
from pathlib import Path
import datetime,hashlib,json,os,re,shutil,socket,threading,time,sys
from urllib.parse import urlsplit,urlunsplit
import requests,yaml
from contextlib import contextmanager

ROOT=Path(__file__).resolve().parents[2]
CFG=yaml.safe_load((ROOT/'configs/data_acquisition.yaml').read_text(encoding='utf-8'))
if os.environ.get('FOREST_RUNTIME_CONFIG'):
    CFG.update(yaml.safe_load(Path(os.environ['FOREST_RUNTIME_CONFIG']).read_text(encoding='utf-8')))
from runtime_paths import resolve_historical_path
REGISTRY=yaml.safe_load((ROOT/'configs/dataset_registry.yaml').read_text(encoding='utf-8'))
RAW=ROOT/'data/raw';META=ROOT/'data/metadata';REPORT=ROOT/'reports';LOG=ROOT/'logs'
LOCK=threading.RLock();RATE_LOCK=threading.Lock();LAST_REQUEST=0.
HTTP_SESSION=requests.Session()
if os.environ.get('FOREST_RUNTIME_CONFIG'):HTTP_SESSION.trust_env=False
HTTP_ADAPTER=requests.adapters.HTTPAdapter(pool_connections=16,pool_maxsize=16,pool_block=True)
HTTP_SESSION.mount('https://',HTTP_ADAPTER);HTTP_SESSION.mount('http://',HTTP_ADAPTER)
for stream in [sys.stdout,sys.stderr]:
    if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8',errors='backslashreplace')
STATUSES={'NOT_STARTED','METADATA_VERIFIED','MANIFEST_READY','SAMPLE_DOWNLOADED','SAMPLE_VERIFIED','CONTINUOUS_PILOT_VERIFIED','PARTIAL_DOWNLOADED','COMPLETE_VERIFIED','AUTH_REQUIRED','NETWORK_BLOCKED','SOURCE_UNAVAILABLE','STORAGE_BLOCKED','VALIDATION_FAILED','SEMANTIC_VALIDATION_PENDING','DEPRECATED','CANDIDATE_REPLACEMENT_VERIFIED'}

def active_registry():
    return {k:v for k,v in REGISTRY.items() if v.get('active',True)}

def effective_dataset(proof):
    """Original sidecars stay immutable: source-directory identity resolves historical D1."""
    p=Path(str(proof['path']).replace('\\','/'))
    if 'forest_type' in p.parts and 'forest_type_cvp' not in p.parts:return 'D1_legacy'
    if 'forest_age_candidate_v4' in p.parts:return 'D5_candidate_v4'
    return proof['dataset']

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def clean_url(value):
    p=urlsplit(str(value));return urlunsplit((p.scheme,p.hostname or '',p.path,'',''))
def safe_error(error):
    text=re.sub(r'https?://[^\s\"\'<>]+','[URL omitted]',str(error))
    text=re.sub(r'(?i)(with url:|for url:)\s*\S+',r'\1 [URL omitted]',text)
    return re.sub(r'(?i)(token|sig|authorization|password|secret)\s*[:=]\s*[^\s,;]+',r'\1=[redacted]',text)[:1200]
def sanitize(value):
    if isinstance(value,dict):return {str(k):sanitize(v) for k,v in value.items() if str(k).lower() not in {'access_token','refresh_token','authorization','client_secret'}}
    if isinstance(value,list):return [sanitize(v) for v in value]
    if isinstance(value,str) and value.startswith(('https://','http://')):return clean_url(value)
    return value
def save_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.tmp')
    with LOCK:
        tmp.write_text(json.dumps(sanitize(value),ensure_ascii=False,indent=2,default=str,allow_nan=False),encoding='utf-8');os.replace(tmp,path)
def hash_file(path,algorithm='sha256'):
    h=hashlib.new(algorithm)
    with resolve_historical_path(path).open('rb') as f:
        for b in iter(lambda:f.read(8*1024**2),b''):h.update(b)
    return h.hexdigest()

@contextmanager
def process_lock(path,timeout=120):
    """Cooperate across Windows processes; lock files are retained, never used as credentials."""
    p=Path(path)
    if p.name.endswith('writer.lock') and ROOT/'data/processed/final_research_dataset_v1' in p.parents:
        from stage1c_freeze_guard import require_unfrozen
        require_unfrozen()
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('a+b') as stream:
        if p.stat().st_size==0:stream.write(b'0');stream.flush()
        deadline=time.monotonic()+timeout
        while True:
            try:
                stream.seek(0)
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()>deadline:raise TimeoutError('Another process owns this acquisition file; resume later')
                time.sleep(.05)
        try:yield
        finally:
            stream.seek(0)
            if os.name=='nt':msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(stream.fileno(),fcntl.LOCK_UN)
def log(event,**data):
    row={'utc':now(),'event':event,**sanitize(data)}
    with LOCK,process_lock(LOG/'.append.lock'):
        with (LOG/'data_acquisition.log').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
    print(event,json.dumps(sanitize(data),ensure_ascii=False,default=str)[:500],flush=True)
def ledger(row):
    with LOCK,process_lock(META/'.append.lock'):
        with (META/'download_manifest.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps({'utc':now(),**sanitize(row)},ensure_ascii=False,default=str)+'\n')
def status(dataset,state,**extra):
    if state not in STATUSES:raise ValueError(state)
    value={'dataset':dataset,'status':state,'updated_utc':now(),**extra};save_json(META/'status'/f'{dataset}.json',value);log('DATASET_STATUS',**value);return value
def proxies(url=None):
    proxy=CFG.get('http_proxy')
    if not proxy:return None
    domains=CFG.get('proxy_domains')
    if domains and url:
        hostname=urlsplit(url).hostname or ''
        if not any(hostname==d or hostname.endswith('.'+d) for d in domains):return None
    p=urlsplit(proxy)
    with socket.create_connection((p.hostname,p.port or 80),timeout=2):pass
    return {'http':proxy,'https':proxy}
def request(method,url,**kwargs):
    global LAST_REQUEST
    with RATE_LOCK:
        delay=CFG['minimum_request_interval_seconds']-(time.monotonic()-LAST_REQUEST)
        if delay>0:time.sleep(delay)
        LAST_REQUEST=time.monotonic()
    kwargs.setdefault('timeout',(CFG['connect_timeout_seconds'],CFG['read_timeout_seconds']));kwargs.setdefault('proxies',proxies(url))
    for attempt in range(CFG['max_retries']+1):
        try:
            response=HTTP_SESSION.request(method,url,**kwargs)
            if method.upper() in ['GET','HEAD'] and response.status_code in [429,500,502,503,504] and attempt<CFG['max_retries']:
                retry=response.headers.get('Retry-After','');response.close();time.sleep(min(float(retry),60) if retry.isdigit() else 2**(attempt+1));continue
            return response
        except (requests.ConnectionError,requests.Timeout):
            if method.upper() not in ['GET','HEAD'] or attempt==CFG['max_retries']:raise
            time.sleep(2**(attempt+1))
def get_json(url,method='GET',payload=None):
    for attempt in range(CFG['max_retries']+1):
        try:
            r=request(method,url,**({'json':payload} if payload is not None else {}));r.raise_for_status();return r.json()
        except Exception as e:
            if attempt==CFG['max_retries'] or isinstance(e,requests.HTTPError) and e.response.status_code in [400,401,403,404]:raise
            retry_after=getattr(getattr(e,'response',None),'headers',{}).get('Retry-After','')
            delay=float(retry_after) if str(retry_after).isdigit() else 15 if isinstance(e,requests.HTTPError) and e.response.status_code==429 else 2**(attempt+1)
            time.sleep(min(delay,60))
def ensure_space(path,required=0):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(Path(path).parent).free<required+CFG['minimum_free_gib']*1024**3:raise OSError('Storage reserve would be crossed; no existing data deleted')
def verified(path):
    path=Path(path);proof=path.with_suffix(path.suffix+'.verified.json')
    if path.exists() and proof.exists():
        r=json.loads(proof.read_text(encoding='utf-8'))
        if path.stat().st_size==r['actual_bytes'] and hash_file(path)==r['sha256']:return r
    return None
def download(item):
    path=Path(item['path'])
    with process_lock(path.with_suffix(path.suffix+'.download.lock')):return _download_locked(item)

def _download_locked(item):
    """Resume the same public file with Range, verify, then atomically publish it."""
    path=Path(item['path']);old=verified(path)
    if old:
        if item.get('expected_bytes') is not None and item['expected_bytes']!=old['actual_bytes']:
            raise ValueError('Cached file differs from current manifest size; original retained')
        current_checksum=item.get('checksum')
        if current_checksum and (current_checksum!=old.get('checksum') or not old.get('checksum_verified')):
            algorithm,expected=current_checksum.split(':',1)
            if hash_file(path,algorithm).lower()!=expected.lower():raise ValueError('Cached file differs from current publisher checksum; original retained')
            old.update(checksum=current_checksum,checksum_verified=True,checksum_rechecked_utc=now())
            save_json(path.with_suffix(path.suffix+'.verified.json'),old);ledger(old)
        log('REUSE_VERIFIED',dataset=item['dataset'],path=str(path));return old
    if path.exists():raise ValueError('Unverified destination exists; retained for inspection: '+str(path))
    size=item.get('expected_bytes');ensure_space(path,int(size or 0));part=path.with_suffix(path.suffix+'.part');state=path.with_suffix(path.suffix+'.resume.json')
    for attempt in range(CFG['max_retries']+1):
        offset=part.stat().st_size if part.exists() else 0;ledger({**item,'status':'MANIFEST_READY','operation':'DOWNLOAD_STARTED','attempt':attempt+1,'resume_byte':offset})
        try:
            if size is None or offset<size:
                headers={'Range':f'bytes={offset}-'} if offset else {}
                if state.exists() and offset:
                    etag=json.loads(state.read_text(encoding='utf-8')).get('etag')
                    if etag:headers['If-Range']=etag
                with request('GET',item['url'],headers=headers,stream=True) as response:
                    response.raise_for_status()
                    if offset and (response.status_code!=206 or not response.headers.get('Content-Range','').startswith(f'bytes {offset}-')):raise ValueError('Range resume not honored; partial preserved')
                    total=response.headers.get('Content-Range','').split('/')[-1] if response.status_code==206 else response.headers.get('Content-Length')
                    if size is None and total and total.isdigit():size=int(total)
                    if offset and state.exists() and json.loads(state.read_text(encoding='utf-8')).get('etag') not in [None,response.headers.get('ETag')]:raise ValueError('ETag changed during resume; partial preserved')
                    save_json(state,{'etag':response.headers.get('ETag'),'expected_bytes':size,'source_url':item['url']})
                    tick=time.monotonic()
                    with part.open('ab' if offset else 'wb') as f:
                        for block in response.iter_content(2*1024**2):
                            if not block:continue
                            f.write(block);offset+=len(block)
                            if size is not None and offset>size:raise ValueError('Source response exceeds expected file size')
                            if time.monotonic()-tick>=30:f.flush();log('DOWNLOAD_PROGRESS',dataset=item['dataset'],file=path.name,bytes=offset,total=size);tick=time.monotonic()
            if size is not None and part.stat().st_size!=size:raise ValueError('Downloaded byte count mismatch')
            checksum=item.get('checksum')
            if checksum:
                algorithm,expected=checksum.split(':',1)
                if hash_file(part,algorithm).lower()!=expected.lower():raise ValueError('Publisher checksum mismatch; partial retained')
            proof={**item,'status':'SAMPLE_DOWNLOADED','actual_bytes':part.stat().st_size,'sha256':hash_file(part),'checksum_verified':bool(checksum),'downloaded_utc':now()}
            os.replace(part,path);save_json(path.with_suffix(path.suffix+'.verified.json'),proof);ledger(proof);log('DOWNLOADED',dataset=item['dataset'],file=path.name,bytes=proof['actual_bytes']);return proof
        except Exception as error:
            ledger({**item,'status':'NETWORK_BLOCKED' if isinstance(error,requests.RequestException) else 'VALIDATION_FAILED','attempt':attempt+1,'error':safe_error(error),'partial_bytes':part.stat().st_size if part.exists() else 0})
            if attempt==CFG['max_retries'] or isinstance(error,ValueError):raise
            time.sleep(2**(attempt+1))
def archive_listing(path):
    import subprocess
    r=subprocess.run([CFG['seven_zip'],'l','-slt',str(path)],capture_output=True,encoding='utf-8',errors='replace',check=True)
    listing=META/(Path(path).name+'.archive_listing.txt');listing.write_text(r.stdout,encoding='utf-8')
    entries=[]
    for block in r.stdout.split('----------\n')[-1].split('\n\n'):
        row=dict(line.split(' = ',1) for line in block.splitlines() if ' = ' in line)
        if row.get('Path'):
            from pathlib import PureWindowsPath,PurePosixPath
            p=row['Path'].replace('\\','/')
            if PureWindowsPath(p).is_absolute() or PurePosixPath(p).is_absolute() or '..' in p.split('/') or row.get('Symbolic Link') or row.get('Hard Link'):raise ValueError('Unsafe archive member')
            entries.append(row)
    save_json(META/(Path(path).name+'.archive_members.json'),entries);return entries
