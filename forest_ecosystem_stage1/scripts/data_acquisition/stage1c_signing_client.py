"""Private Unix-socket SAS cache; ephemeral credentials remain only in memory."""
import datetime as dt,hashlib,json,os,socket,time,threading
from urllib.parse import urlsplit,urlunsplit,parse_qs
from pathlib import Path
from common import ROOT
FOLDER=Path.home()/'.cache/forest_stage1c_runtime'
SOCKET=FOLDER/('pc-sign-'+hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]+'.sock')
LOCAL=threading.local()
CACHE={};CACHE_LOCK=threading.Lock()

class SigningError(RuntimeError):pass

def command(value):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
        sock.settimeout(120)
        for attempt in range(100):
            try:sock.connect(str(SOCKET));break
            except BlockingIOError:
                if attempt==99:raise
                time.sleep(.1)
        sock.sendall((json.dumps(value)+'\n').encode())
        with sock.makefile('r') as stream:reply=json.loads(stream.readline())
    if 'error' in reply:raise SigningError(reply['error'])
    return reply

def signed_url(href):
    p=urlsplit(href);key=(p.netloc,p.path.split('/')[1])
    with CACHE_LOCK:
        old=CACHE.get(key)
        if old and old[1]>dt.datetime.now(dt.timezone.utc):url=urlunsplit((p.scheme,p.netloc,p.path,old[0],''))
        else:
            url=command({'action':'sign','href':href})['url'];query=urlsplit(url).query;parts=parse_qs(query)
            if parts.get('sr')==['c'] and parts.get('se'):CACHE[key]=(query,dt.datetime.fromisoformat(parts['se'][0].replace('Z','+00:00')))
    LOCAL.last_signature=(href,hashlib.sha256(urlsplit(url).query.encode()).hexdigest())
    return url
def invalidate(href):
    last=getattr(LOCAL,'last_signature',(None,None))
    fingerprint=last[1] if last[0]==href else None;p=urlsplit(href);key=(p.netloc,p.path.split('/')[1])
    with CACHE_LOCK:
        old=CACHE.get(key)
        if old and fingerprint==hashlib.sha256(old[0].encode()).hexdigest():CACHE.pop(key,None)
    command({'action':'invalidate','href':href,'signature_fingerprint':fingerprint})
