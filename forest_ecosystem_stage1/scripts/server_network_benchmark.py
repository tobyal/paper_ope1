"""Bounded actual Range comparison of direct and inspected SSH proxy routes."""
import hashlib,json,sys,time,concurrent.futures
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import requests
from common import META,REPORT,save_json,safe_error
from download_stac import signed_url

def check(job):
    name,href,route=job;session=requests.Session();session.trust_env=False;start=time.monotonic()
    proxy={'http':'http://127.0.0.1:17892','https':'http://127.0.0.1:17892'} if route=='verified_server_ssh_forward' else None
    try:
        with session.get(href,headers={'Range':'bytes=0-524287','Accept-Encoding':'identity'},proxies=proxy,timeout=(15,30)) as r:
            r.raise_for_status();body=r.content
            if r.status_code!=206 or not r.headers.get('Content-Range','').startswith('bytes 0-524287/'):raise ValueError('Actual 512 KiB range not honored')
            return {'source':name,'route':route,'status':'PASS','bytes':len(body),'elapsed_seconds':time.monotonic()-start,'sha256':hashlib.sha256(body).hexdigest()}
    except Exception as exc:return {'source':name,'route':route,'status':'FAILED','elapsed_seconds':time.monotonic()-start,'error':safe_error(exc)}
    finally:session.close()

items=json.loads((META/'stac_continuous/D3/national_frozen_stage1c/2003.json').read_text())['features']
item=next(i for i in items if '.h27v04.' in i['id'])
urls={'PC_COG':signed_url(item['assets']['sur_refl_b01']['href']),
      'SRTM':'https://opentopography.s3.sdsc.edu/raster/SRTM_GL1/SRTM_GL1_srtm/N44E127.tif'}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    results=list(pool.map(check,[(name,url,route) for name,url in urls.items() for route in ['direct','verified_server_ssh_forward']]))
save_json(REPORT/'stage1c_network_route_benchmark.json',{'results':results,'selection_requires_equal_content':True});print(json.dumps(results,indent=2))
