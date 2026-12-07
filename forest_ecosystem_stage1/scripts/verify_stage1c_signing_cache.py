import concurrent.futures,json,sys,time
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import META,REPORT,save_json
from stage1c_signing_client import command,signed_url

items=json.loads((META/'stac_continuous/D3/national_frozen_stage1c/2003.json').read_text())['features']
href=items[0]['assets']['sur_refl_b01']['href'];before=command({'action':'stats'});start=time.monotonic()
with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:values=list(pool.map(signed_url,[href]*32))
after=command({'action':'stats'})
if len(set(values))!=1 or any(urlsplit(v).path!=urlsplit(href).path for v in values):raise ValueError('Source signature identity changed')
misses=after['upstream_cache_misses']-before['upstream_cache_misses']
if misses>1:raise ValueError('Repeated upstream signing despite valid shared cache')
result={'status':'PASS','private_client_calls':32,'remote_signature_requests':misses,'seconds':time.monotonic()-start,
  'same_public_source_identity':True,'cache_stats':after,'signed_urls_not_persisted':True}
save_json(REPORT/'stage1c_signing_cache_gate.json',result);print(json.dumps(result,indent=2),flush=True)
