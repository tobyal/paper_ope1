"""Cross-process project-wide concurrency/rate limits and real request telemetry."""
import contextlib,fcntl,json,os,random,sqlite3,threading,time
from pathlib import Path
import psutil
from common import META,ROOT,save_json,safe_error
STATE=META/'performance';LOCAL=threading.local()
SCHEMA_PID=None
EVENT_LOCK=threading.Lock()
DEFAULT={'phase':'optimized','gee':16,'pc':16,'cpu':24,'gee_rps':20,'pc_rps':24,'gee_max':32,'pc_max':32}

def control():
    path=STATE/'control.json'
    return DEFAULT|json.loads(path.read_text()) if path.exists() else DEFAULT.copy()

@contextlib.contextmanager
def db():
    global SCHEMA_PID
    STATE.mkdir(parents=True,exist_ok=True);conn=sqlite3.connect(STATE/'telemetry.sqlite',timeout=30,isolation_level=None)
    try:
        conn.execute('PRAGMA busy_timeout=30000')
        identity=(os.getpid(),str(STATE))
        if SCHEMA_PID!=identity:
            with (STATE/'.schema.lock').open('a+b') as handle:
                fcntl.flock(handle,fcntl.LOCK_EX)
                conn.execute('PRAGMA journal_mode=WAL')
                conn.execute('CREATE TABLE IF NOT EXISTS events (stamp REAL, service TEXT, operation TEXT, endpoint TEXT, elapsed REAL, ok INT, status INT, attempt INT, bytes INT, pid INT)')
                conn.execute('CREATE TABLE IF NOT EXISTS rate (service TEXT PRIMARY KEY, next REAL)')
                conn.execute('CREATE TABLE IF NOT EXISTS active (service TEXT, slot INT, pid INT, started REAL, PRIMARY KEY(service,slot))')
            SCHEMA_PID=identity
        yield conn
        if conn.in_transaction:conn.commit()
    except Exception:
        if conn.in_transaction:conn.rollback()
        raise
    finally:conn.close()

def event(service,operation,endpoint,elapsed,ok,status=0,attempt=0,nbytes=0,**details):
    # Append-only per-process telemetry cannot block production on SQLite DDL
    # or concurrent writer locks. The original database remains immutable evidence.
    row={'stamp':time.time(),'service':service,'operation':operation,'endpoint':endpoint,'elapsed':elapsed,'ok':int(ok),
      'status':status,'attempt':attempt,'bytes':nbytes,'pid':os.getpid(),**details}
    folder=STATE/'request_events';folder.mkdir(parents=True,exist_ok=True)
    with EVENT_LOCK:
        with (folder/(str(os.getpid())+'.jsonl')).open('a') as out:out.write(json.dumps(row)+'\n')

def read_events(since=0):
    result=[]
    if (STATE/'telemetry.sqlite').exists():
        with db() as conn:
            conn.row_factory=sqlite3.Row
            result.extend(dict(row) for row in conn.execute('SELECT * FROM events WHERE stamp>?',(since,)))
    for path in (STATE/'request_events').glob('*.jsonl'):
        if path.stat().st_mtime<since:continue
        for line in path.read_text().splitlines():
            try:row=json.loads(line)
            except json.JSONDecodeError:continue # concurrent final line only
            if row['stamp']>since:result.append(row)
    return result

def rate(service):
    key=service+'_rps';maximum=float(control().get(key,20))
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/('.rate-'+service+'.state')).open('a+b') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);handle.seek(0);raw=handle.read();old=float(raw) if raw else 0
        when=max(time.time(),old);handle.seek(0);handle.truncate();handle.write(str(when+1/maximum).encode());handle.flush()
    time.sleep(max(0,when-time.time()))

@contextlib.contextmanager
def slot(service,metadata=False):
    depths=getattr(LOCAL,'depths',{});LOCAL.depths=depths
    if depths.get(service,0):
        depths[service]+=1
        try:yield
        finally:depths[service]-=1
        return
    STATE.mkdir(parents=True,exist_ok=True);handle=None;started=time.monotonic()
    while handle is None:
        cfg=control();limit=int(cfg[service])
        if cfg.get('pause_'+service,False):time.sleep(2);continue
        if cfg.get('cooldown_until_'+service,0)>time.time():time.sleep(min(2,cfg['cooldown_until_'+service]-time.time()));continue
        if psutil.virtual_memory().available<8*1024**3 or psutil.disk_usage(ROOT).free<42*1024**3:time.sleep(2);continue
        # One PC slot is reserved inside the total cap for STAC/signature
        # refresh. Data readers can never starve a token renewal.
        indices=range(limit)
        if service=='pc':indices=range(1) if metadata else range(1,max(2,limit))
        for index in indices:
            candidate=(STATE/(f'.{service}-slot-{index:02d}.lock')).open('a+b')
            try:fcntl.flock(candidate,fcntl.LOCK_EX|fcntl.LOCK_NB);handle=candidate;break
            except BlockingIOError:candidate.close()
        if handle is None:
            maximum_wait=60 if metadata else 1800
            if time.monotonic()-started>maximum_wait:raise TimeoutError('Global '+service+' resource wait exceeded bounded queue time')
            time.sleep(.05+random.random()*.10)
    depths[service]=1
    try:yield
    finally:
        depths[service]=0
        fcntl.flock(handle,fcntl.LOCK_UN);handle.close()

def status_of(exc):
    for e in [exc,getattr(exc,'__cause__',None),getattr(exc,'__context__',None)]:
        if e is None:continue
        status=getattr(getattr(e,'resp',None),'status',None) or getattr(getattr(e,'response',None),'status_code',None)
        if status:return int(status)
    text=str(exc).lower()
    if 'too many requests' in text or '429' in text:return 429
    if 'timed out' in text or 'timeout' in text:return 408
    return 0

def reduce_limit(service,reason):
    if service not in ['gee','pc']:return
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/'.control.lock').open('a+b') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);cfg=control();old=cfg[service];cfg[service]=max(2,int(old*.75));cfg['last_reduction_epoch']=time.time()
        rate_key=service+'_rps';old_rate=cfg[rate_key];cfg[rate_key]=max(1,old_rate*.75)
        cfg['cooldown_until_'+service]=time.time()+30
        cfg['last_reduction']={'service':service,'reason':reason,'from':old,'to':cfg[service],'rps_from':old_rate,'rps_to':cfg[rate_key]};save_json(STATE/'control.json',cfg)

def backoff(attempt,retry_after=None):
    delay=float(retry_after) if retry_after and str(retry_after).isdigit() else 2**(attempt+1)
    time.sleep(min(60,delay)+random.uniform(0,.75))

def install_catalogue_transport():
    """STAC/signature calls share PC slots; scope is explicit public PC hosts."""
    import common
    from urllib.parse import urlsplit
    if getattr(common.request,'_forest_catalogue_limited',False):return
    original=common.request
    def measured(method,url,**kwargs):
        if urlsplit(url).hostname!='planetarycomputer.microsoft.com':return original(method,url,**kwargs)
        operation='stac' if '/stac/' in url else 'signature'
        kwargs.setdefault('timeout',(5,15) if operation=='signature' else (10,45));kwargs.setdefault('proxies',common.proxies(url))
        for attempt in range(3):
            with slot('pc',metadata=True):
                rate('pc');started=time.monotonic()
                try:
                    response=common.HTTP_SESSION.request(method,url,**kwargs)
                    status=response.status_code;ok=status<400
                    event('pc',operation,'planetarycomputer',time.monotonic()-started,ok,status,attempt,len(response.content))
                    if status not in [429,500,502,503,504] or attempt==2:return response
                    retry=response.headers.get('Retry-After');response.close()
                    if status==429:reduce_limit('pc','HTTP 429 '+operation)
                except Exception as exc:
                    status=status_of(exc);event('pc',operation,'planetarycomputer',time.monotonic()-started,False,status,attempt)
                    if attempt==2:raise
                    retry=None
            backoff(attempt,retry)
    measured._forest_catalogue_limited=True;common.request=measured
