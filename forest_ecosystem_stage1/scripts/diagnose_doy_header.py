import sys,json,time,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import META,REPORT,save_json,safe_error
from stage1c_stream import fetch_range
catalog=json.loads((META/'stac_continuous/D3/national_frozen_stage1c/2003.json').read_text())['features']
item=max([i for i in catalog if i['properties']['start_datetime'][:10]=='2003-01-01' and '.h25v03.' in i['id']],key=lambda i:i['id'].split('.')[-1])
start=time.monotonic()
try:
    body,headers,total=fetch_range(item['assets']['sur_refl_day_of_year']['href'],'bytes=0-16383')
    result={'status':'PASS','bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),'file_bytes':total,'route':headers.get('X-Forest-Network-Route'),'elapsed_seconds':time.monotonic()-start}
except Exception as exc:result={'status':'FAILED','error':safe_error(exc),'elapsed_seconds':time.monotonic()-start}
save_json(REPORT/'stage1c_doy_header_probe.json',result);print(json.dumps(result))
