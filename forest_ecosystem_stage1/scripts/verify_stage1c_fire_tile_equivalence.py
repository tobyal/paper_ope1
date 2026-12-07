"""Compare both readers on retained real fire windows; network is forbidden."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import numpy as np
from rasterio.windows import Window
from common import ROOT,RAW,META,REPORT,hash_file,save_json
from stream_stac import read_asset
from stage1c_blockset_reader import read_asset_set
from stage1c_native_support import BASE,identity
from download_stac import ASSETS

class NoNetwork:
    def add(self,*args):raise AssertionError('Validation must reuse a verified local source window')

def main():
    catalogue={}
    for path in META.glob('D8_items_*.json'):
        for item in json.loads(path.read_text())['features']:catalogue[item['id']]=item
    results=[]
    for proof_path in sorted((RAW/'modis_burned_area').glob('*/*.verified.json')):
        p=json.loads(proof_path.read_text());item=catalogue[p['source_item']];key=p['source_asset'];win=Window(*p['native_window'])
        old=read_asset(NoNetwork(),'D8',item,key,win)
        block={'block_id':'retained_real_window','window':list(win.flatten()),'shape':[int(win.height),int(win.width)]}
        new=read_asset_set(NoNetwork(),'D8',item,key,[block])[block['block_id']]
        if old[1].dtype!=new[1].dtype or not np.array_equal(old[1],new[1]) or old[3]!=new[3] or old[4]!=new[4]:raise ValueError('Fire native reader changed real retained values/geometry')
        if old[2]['raw_array_sha256']!=new[2]['raw_array_sha256'] or old[2]['network_payload_bytes'] or new[2]['network_payload_bytes']:raise ValueError('Fire array SHA or zero-network invariant failed')
        results.append({'source_item':item['id'],'asset':key,'window':list(win.flatten()),'shape':list(old[1].shape),
            'source_file_sha256':p['sha256'],'raw_array_sha256':old[2]['raw_array_sha256'],'equal':True,'network_payload_bytes':0})
    actual={(int(r['source_item'].split('.A')[1][:4]),r['asset']) for r in results}
    expected={(year,asset) for year in [2003,2010,2018,2020] for asset in ASSETS['D8']}
    if len(results)!=len(expected) or actual!=expected:raise ValueError('Retained fire windows do not cover the four historical years and required native assets')
    revision=identity({'code':hash_file(ROOT/'scripts/data_acquisition/stage1c_auxiliary.py'),
      'weights_code':hash_file(ROOT/'scripts/data_acquisition/stage1c_native_support.py'),'domain':hash_file(META/'final_dataset_v1/spatial_grid_registry.parquet')})
    previous=json.loads((BASE/'quality_control/D8/dates/2005-10-01.json').read_text())
    if revision!=previous['revision']:raise ValueError('Fire scientific code/checkpoint identity changed')
    save_json(REPORT/'stage1c_fire_tile_equivalence.json',{'status':'PASS','real_retained_windows':results,'source_years':[2003,2010,2018,2020],
        'scientific_revision_unchanged':revision,'native_arrays_and_geometry_exactly_equal':True,'remote_requests':0,
        'reader_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_blockset_reader.py'),
        'execution_adapter_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_fire_tile_runtime.py')})
    print('FIRE_TILE_REAL_RETAINED_EQUIVALENCE_PASS',len(results),flush=True)

if __name__=='__main__':main()
