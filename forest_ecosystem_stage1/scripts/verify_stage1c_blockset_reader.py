"""Compare reconstructed real native arrays with pre-existing validated SHA256."""
import hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import numpy as np
from common import ROOT,REPORT,save_json,hash_file
from stream_stac import discover_year
from stage1c_blockset_reader import read_blockset

def main():
    case=json.loads((REPORT/'stage1c_cross_tile_gate.json').read_text())['pair'][0];results=[]
    region={'region_id':'engineering_lat30_cross_tile','bbox':[118.05,29.95,118.15,30.05]}
    for dataset in ['D3','D4']:
        source=next(s for s in case['source_records'] if s['dataset']==dataset)
        item=next(i for i in discover_year(dataset,region,int(case['date'][:4])) if i['id']==source['item'])
        col,row,width,height=map(int,source['assets'][0]['native_window']);split=max(1,height//2)
        blocks=[{'block_id':'top','window':[col,row,width,split],'shape':[split,width]},
                {'block_id':'bottom','window':[col,row+split,width,height-split],'shape':[height-split,width]}]
        if height<2:raise ValueError('Engineering window too small to split')
        data=read_blockset(dataset,item,blocks)
        for asset in source['assets']:
            name=asset['source_asset'];combined=np.vstack([data['top'][0][name],data['bottom'][0][name]])
            if hashlib.sha256(combined.tobytes()).hexdigest()!=asset['raw_array_sha256']:raise ValueError('Shared-handle native array changed')
        results.append({'dataset':dataset,'source_item':item['id'],'native_asset_count':len(source['assets']),'reassembled_arrays_identical':True,
                        'network_payload_bytes':sum(p['network_payload_bytes'] for b in data.values() for p in b[1])})
    save_json(REPORT/'stage1c_blockset_reader_gate.json',{'status':'PASS','checks':results,'reader_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_blockset_reader.py')})
    print('BLOCKSET_NATIVE_READER_PASS',len(results),flush=True)

if __name__=='__main__':main()
