"""Small real server downloads and environment evidence; no secrets in output."""
from pathlib import Path
import concurrent.futures, hashlib, json, os, platform, re, shutil, subprocess, sys, time
from urllib.parse import urlsplit, urlunsplit
import requests

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/metadata/server_migration'; OUT.mkdir(parents=True,exist_ok=True)

def clean(url):
    p=urlsplit(url);return urlunsplit((p.scheme,p.hostname or '',p.path,'',''))

def probe(name,url,route,range_read=False):
    session=requests.Session();session.trust_env=False
    if route!='direct':session.proxies={'http':route,'https':route}
    start=time.monotonic()
    try:
        with session.get(url,headers={'Range':'bytes=0-1023'} if range_read else {},timeout=(10,20),stream=True) as response:
            body=next(response.iter_content(1024),b'')
            result={'platform':name,'route':route,'url':clean(url),'http_status':response.status_code,
                    'bytes_received':len(body),'content_range':response.headers.get('Content-Range'),
                    'content_type':response.headers.get('Content-Type'), 'seconds':round(time.monotonic()-start,3),
                    'sample_sha256':hashlib.sha256(body).hexdigest(),
                    'pass':response.status_code==(206 if range_read else 200) and len(body)>0}
            if result['pass']:(OUT/('access_'+name+'_'+('direct' if route=='direct' else 'tunnel')+'.bin')).write_bytes(body)
            return result
    except Exception as exc:
        return {'platform':name,'route':route,'url':clean(url),'pass':False,'error_type':type(exc).__name__,
                'seconds':round(time.monotonic()-start,3)}

def main():
    meta=ROOT/'data/metadata'
    d5=json.loads((meta/'D5_v4_source_stage1b.json').read_text())
    folders=re.findall(r'https://drive.google.com/[^\s"<>]+',d5['description'])
    targets=[('STAC','https://planetarycomputer.microsoft.com/api/stac/v1',False),
             ('Zenodo','https://zenodo.org/api/records/22766916',False),
             ('Figshare','https://api.figshare.com/v2/articles/24464170/versions/5',False),
             ('Google_Drive',folders[0] if folders else 'https://drive.google.com',False),
             ('Hansen',json.loads((meta/'D9_tiles.json').read_text())[0]['url'],True),
             ('SRTM',json.loads((meta/'D7_tiles.json').read_text())[0]['url'],True),
             ('GEE_network','https://earthengine.googleapis.com/$discovery/rest?version=v1',False)]
    results=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(probe,name,url,route,ran) for route in ['direct','http://127.0.0.1:17892'] for name,url,ran in targets]
        for f in concurrent.futures.as_completed(futures):
            row=f.result();results.append(row);print(json.dumps(row),flush=True)
    # Signed COG URL exists only in memory, never in reports or logs.
    path=meta/'stac_continuous/D4/southeast_mixed_forest/2014.json'
    if not path.exists():path=next((meta/'stac_continuous/D4').glob('*/*.json'))
    item=json.loads(path.read_text())['features'][0]
    href=item['assets']['Gpp_500m']['href']
    for route in ['direct','http://127.0.0.1:17892']:
        session=requests.Session();session.trust_env=False
        if route!='direct':session.proxies={'http':route,'https':route}
        try:
            response=session.get('https://planetarycomputer.microsoft.com/api/sas/v1/sign',params={'href':href},timeout=(10,20));response.raise_for_status()
            row=probe('COG_Range',response.json()['href'],route,True);row['source_item']=item['id']
        except Exception as exc:row={'platform':'COG_Range','route':route,'pass':False,'error_type':type(exc).__name__}
        results.append(row);print(json.dumps(row),flush=True)
    (OUT/'platform_access.json').write_text(json.dumps(results,indent=2))
    import ee
    gee={'project':'myproject-516718','credential_file_present':(Path.home()/'.config/earthengine/credentials').exists()}
    try:
        ee.Initialize(project='myproject-516718');gee['initialize']='PASS'
        gee['era5_count_1981_01']=ee.ImageCollection('ECMWF/ERA5_LAND/DAILY_AGGR').filterDate('1981-01-01','1981-02-01').size().getInfo()
        gee['mcd12_count_2003']=ee.ImageCollection('MODIS/061/MCD12Q1').filterDate('2003-01-01','2004-01-01').size().getInfo()
    except Exception as exc:
        gee['initialize']='AUTH_OR_NETWORK_BLOCKED';gee['error_type']=type(exc).__name__
        # Do not serialize arbitrary provider exceptions, which may contain URLs with tokens.
        gee['authentication_required']='authorize' in str(exc).lower() or 'credentials' in str(exc).lower()
    (OUT/'gee_server_status.json').write_text(json.dumps(gee,indent=2));print(json.dumps(gee),flush=True)
    info={'os':platform.platform(),'python':sys.version,'python_executable':sys.executable,
          'cpu_logical':os.cpu_count(),'project_root':str(ROOT),'disk':shutil.disk_usage(ROOT)._asdict(),
          'git_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
          'migration_only':True,'network_note':'17892 is an existing explicitly forwarded SSH proxy on SERVER, not a copied Windows proxy configuration; direct route preferred.'}
    (OUT/'environment.json').write_text(json.dumps(info,indent=2))

if __name__=='__main__':main()
