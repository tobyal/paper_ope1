"""Gate transport-only fixes without invalidating verified scientific blocks."""
import ast,hashlib,importlib.util,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import numpy as np
from rasterio.windows import Window
from unittest.mock import patch
from common import ROOT,META,REPORT,hash_file,save_json
import stage1c_stream as stream
from stream_stac import discover_year

def function_bodies(path):
    tree=ast.parse(Path(path).read_text())
    return {n.name:ast.dump(n,include_attributes=False) for n in tree.body if isinstance(n,ast.FunctionDef)}

def main():
    state=ROOT/'data/processed/final_research_dataset_v1/quality_control/modis'
    old=ROOT/'data/metadata/server_migration/code_history/stage1c_modis_initial.py';new=ROOT/'scripts/data_acquisition/stage1c_modis.py'
    before=function_bodies(old);after=function_bodies(new)
    checked=[k for k in before if k!='main']
    if any(before[k]!=after[k] for k in checked):raise ValueError('Scientific function changed')
    closures=[]
    class Response:
        status_code=206;headers={'Content-Range':'bytes 0-3/10'}
        def __enter__(self):return self
        def __exit__(self,*args):closures.append(True)
        def raise_for_status(self):pass
        def iter_content(self,size):raise TimeoutError('simulated truncated streaming body')
    with patch.object(stream.HTTP_SESSION,'get',return_value=Response()),patch.object(stream,'signed_url',return_value='https://example.invalid/test.tif'):
        for _ in range(20):
            try:stream.fetch_range('ignored','bytes=0-3')
            except TimeoutError:pass
    if len(closures)!=20:raise ValueError('Failed responses leaked')
    verified=[]
    for proof in sorted((state/'block_checkpoints').glob('*/*/*.json')):
        p=json.loads(proof.read_text());path=proof.with_suffix('.parquet')
        if hash_file(path)!=p['sha256']:raise ValueError('Existing block corrupted')
        verified.append({'path':str(path.relative_to(ROOT)),'identity':p['identity'],'sha256':p['sha256']})
    gate=json.loads((REPORT/'stage1c_cross_tile_gate.json').read_text());case=gate['pair'][0]
    sources=[next(s for s in case['source_records'] if s['dataset']==d) for d in ['D3','D4']];real=[]
    region={'region_id':'engineering_lat30_cross_tile','bbox':[118.05,29.95,118.15,30.05]}
    for source in sources:
        dataset=source['dataset'];item=next(i for i in discover_year(dataset,region,int(case['date'][:4])) if i['id']==source['item'])
        first=source['assets'][0];raw,prov,af,crs=stream.read_item(dataset,item,window=Window(*first['native_window']),force_remote=True)
        expected={p['source_asset']:p['raw_array_sha256'] for p in source['assets']}
        for p in prov:
            if p['raw_array_sha256']!=expected[p['source_asset']]:raise ValueError('Real native values changed after transport fix')
        real.append({'dataset':dataset,'source_item':item['id'],'native_array_sha256_identical':True,'asset_count':len(prov)})
    result={'status':'PASS','scientific_functions_AST_unchanged':checked,'failed_streaming_responses_closed':len(closures),
        'verified_blocks_preserved':verified,'real_source_checks':real,
        'implementation':{'driver':hash_file(new),'transport':hash_file(ROOT/'scripts/data_acquisition/stage1c_stream.py'),
            'bridge':hash_file(ROOT/'scripts/data_acquisition/stage1c_process_bridge.py'),
            'bridge_worker':hash_file(ROOT/'scripts/data_acquisition/stage1c_http_bridge_worker.py')},
        'changes':'Close responses in all exception paths, validate requested range, stable block order; no QA/scale/area/temporal formula change.'}
    save_json(state/'implementation_compatibility.json',result);print('MODIS_TRANSPORT_COMPATIBILITY_PASS',len(verified),len(real),flush=True)

if __name__=='__main__':main()
