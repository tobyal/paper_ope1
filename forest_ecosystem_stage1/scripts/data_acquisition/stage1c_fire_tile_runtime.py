"""Group pending fire windows by source tile while retaining one_burn unchanged."""
import collections,concurrent.futures,json,threading
from common import hash_file
from stage1c_blockset_reader import read_blockset
from stage1c_auxiliary_support import plan_for

ORIGINAL_POOL=concurrent.futures.ThreadPoolExecutor
LOCAL=threading.local()

def install(core):
    original_read=core.read_item
    expected=collections.Counter((b['h'],b['v']) for b in plan_for('D8')['blocks'])
    def cached_read(dataset,item,bbox=None,window=None,force_remote=False):
        cache=getattr(LOCAL,'cache',None)
        if cache is None:return original_read(dataset,item,bbox,window,force_remote)
        return cache[(dataset,item['id'],tuple(window.flatten()))]
    core.read_item=cached_read

    def process_tile(entries):
        try:
            pending=[];populated=[]
            for job,future in entries:
                b,date,item,fy,revision=job
                p=core.BASE/'quality_control/D8/blocks'/date/(b['block_id']+'.parquet')
                if p.with_suffix('.json').exists():future.set_result(core.one_burn(job));continue
                pending.append((job,future))
                if item and json.loads((core.WEIGHT_STATE/'weights'/f'forest_map_year={fy}'/(b['block_id']+'.json')).read_text())['rows']:populated.append(b)
            if not pending:return
            job=pending[0][0];item=job[2];raw=read_blockset('D8',item,populated) if populated else {}
            LOCAL.cache={('D8',item['id'],tuple(b['window'])):raw[b['block_id']] for b in populated}
            try:
                for job,future in pending:
                    result=core.one_burn(job);future.set_result(result)
                    print('FIRE_NATIVE_TILE_BLOCK_VERIFIED',job[1],job[0]['block_id'],flush=True)
            finally:LOCAL.cache=None
        except BaseException as exc:
            for _,future in entries:
                if not future.done():future.set_exception(exc)

    class GroupedPool:
        def __init__(self):self.pool=ORIGINAL_POOL(max_workers=8);self.pending={}
        def submit(self,fn,job):
            if fn is not core.one_burn:raise ValueError('Unexpected grouped fire operation')
            block,date=job[:2];key=(date,block['h'],block['v']);future=concurrent.futures.Future()
            entries=self.pending.setdefault(key,[]);entries.append((job,future))
            if len(entries)==expected[key[1:]]:
                self.pool.submit(process_tile,entries);del self.pending[key]
            return future
        def __enter__(self):return self
        def __exit__(self,*args):
            # A partial submission must not silently leave unresolved Futures.
            for entries in self.pending.values():self.pool.submit(process_tile,entries)
            self.pending.clear();self.pool.shutdown(wait=True)

    def factory(*args,**kwargs):
        return GroupedPool() if kwargs.get('max_workers')==2 else ORIGINAL_POOL(*args,**kwargs)
    core.concurrent.futures.ThreadPoolExecutor=factory
