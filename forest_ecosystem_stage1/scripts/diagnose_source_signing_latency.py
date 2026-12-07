import sys,time,json
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import META,REPORT,save_json
from download_stac import signed_url
catalog=json.loads((META/'stac_continuous/D3/national_frozen_stage1c/2003.json').read_text())
item=next(i for i in catalog['features'] if '.h24v04.' in i['id']);href=item['assets']['sur_refl_b01']['href'];results=[]
for attempt in range(3):
    start=time.monotonic();url=signed_url(href);params=parse_qs(urlsplit(url).query)
    results.append({'attempt':attempt,'elapsed_seconds':time.monotonic()-start,'signed_resource_scope':params.get('sr'),'expiry':params.get('se')})
save_json(REPORT/'stage1c_source_signing_latency.json',{'source_item':item['id'],'results':results});print(json.dumps(results))
