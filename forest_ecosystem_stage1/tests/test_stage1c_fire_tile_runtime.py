"""Scheduling fixtures only; no fabricated scientific observations/results."""
import concurrent.futures,json,sys,threading,types
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
from rasterio.windows import Window

def test_grouped_reader_skips_verified_blocks_and_keeps_tile_caches_separate(tmp_path,monkeypatch):
    import stage1c_fire_tile_runtime as runtime
    blocks=[{'block_id':f't{tile}b{j}','h':tile,'v':0,'window':[j,0,1,1]} for tile in [1,2] for j in [0,1]]
    monkeypatch.setattr(runtime,'plan_for',lambda dataset:{'blocks':blocks})
    weights=tmp_path/'weights/forest_map_year=2000';weights.mkdir(parents=True)
    for b in blocks:(weights/(b['block_id']+'.json')).write_text(json.dumps({'rows':1}))
    prior=tmp_path/'quality_control/D8/blocks/2005-01-01/t1b0.json';prior.parent.mkdir(parents=True);prior.write_text('{}')
    barrier=threading.Barrier(2);reads=[]
    def read(dataset,item,needed):
        reads.extend(b['block_id'] for b in needed);barrier.wait(timeout=5)
        return {b['block_id']:item['id'] for b in needed}
    monkeypatch.setattr(runtime,'read_blockset',read)
    core=types.SimpleNamespace(BASE=tmp_path,WEIGHT_STATE=tmp_path,concurrent=types.SimpleNamespace(futures=types.SimpleNamespace(ThreadPoolExecutor=concurrent.futures.ThreadPoolExecutor)))
    core.read_item=lambda *a,**k:(_ for _ in ()).throw(AssertionError('Unexpected remote read'))
    def one(job):
        b,date,item,*_=job
        if b['block_id']=='t1b0':return 'verified'
        return core.read_item('D8',item,window=Window(*b['window']))
    core.one_burn=one;runtime.install(core)
    with core.concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(one,(b,'2005-01-01',{'id':f'tile{b["h"]}'},2000,'unchanged')) for b in blocks]
        assert [f.result(timeout=10) for f in futures]==['verified','tile1','tile2','tile2']
    assert sorted(reads)==['t1b1','t2b0','t2b1']
