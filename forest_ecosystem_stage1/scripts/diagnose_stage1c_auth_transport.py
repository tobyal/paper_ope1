"""Inspect only public OAuth endpoint/network status, never credential values."""
import json,sys,time
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import ee,requests
from common import safe_error,REPORT,save_json
from server_gee import initialize
args=ee.oauth.get_credentials_arguments();url=args.get('token_uri','https://oauth2.googleapis.com/token')
result={'token_endpoint_host':urlsplit(url).hostname,'network_checks':[]}
for n in range(3):
    started=time.monotonic()
    try:
        with requests.Session() as session:
            with session.get(url,timeout=(10,20)) as response:record={'status':response.status_code}
    except Exception as exc:record={'error_class':type(exc).__name__,'error':safe_error(exc)}
    result['network_checks'].append(record|{'seconds':time.monotonic()-started})
try:
    initialize();result['existing_credentials_initialization']='PASS'
    result['actual_ERA5_collection_size']=ee.ImageCollection('ECMWF/ERA5_LAND/DAILY_AGGR').filterDate('1981-01-01','1981-01-02').size().getInfo()
except Exception as exc:result['initialization_error']={'type':type(exc).__name__,'error':safe_error(exc)}
save_json(REPORT/'stage1c_auth_transport_diagnostic.json',result);print(json.dumps(result,indent=2))
