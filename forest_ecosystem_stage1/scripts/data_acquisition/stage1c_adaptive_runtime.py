"""Execution-only adapters; imported scientific functions and identities retained."""
import concurrent.futures,json,math,os,subprocess,sys,time
from pathlib import Path
from common import ROOT,META,save_json,process_lock
from stage1c_throttle import STATE,control,slot
import stage1c_climate
ORIGINAL_BUDGET=stage1c_climate.budget
ORIGINAL_PROCESS_POOL=concurrent.futures.ProcessPoolExecutor
ORIGINAL_THREAD_POOL=concurrent.futures.ThreadPoolExecutor
STATIC=None;ORIGINAL_TILE=None

def cached_budget():
    path=STATE/'storage_budget_snapshot.json'
    with process_lock(STATE/'.budget.lock',timeout=120):
        if path.exists():
            result=json.loads(path.read_text())
            if time.time()-result['epoch']<30:return result
        result=ORIGINAL_BUDGET()|{'epoch':time.time(),'headroom_gib':2,'maximum_inflight_GEE_payload_gib':1}
        save_json(path,result);return result

def cpu_tile(job):
    with slot('cpu'):return ORIGINAL_TILE(job)

class ModisPool(ORIGINAL_PROCESS_POOL):
    def __init__(self,*args,**kwargs):
        # Tiles share the existing global PC limiter. More tile workers reduce
        # end-of-date stragglers without expanding request capacity or windows.
        if kwargs.get('max_workers')==2:kwargs['max_workers']=min(16,max(2,int(control()['cpu'])))
        super().__init__(*args,**kwargs)

class FirePool(ORIGINAL_THREAD_POOL):
    def __init__(self,*args,**kwargs):
        if kwargs.get('max_workers')==2:kwargs['max_workers']=8
        super().__init__(*args,**kwargs)

class LandcoverPool(ORIGINAL_PROCESS_POOL):
    def __init__(self,*args,**kwargs):
        # Back off this affected module after measured proxy resets; other
        # GEE producers continue under the unchanged shared global controller.
        kwargs['max_workers']=min(2,kwargs.get('max_workers',2))
        super().__init__(*args,**kwargs)

class StaticPool(ORIGINAL_PROCESS_POOL):
    def __init__(self,*args,**kwargs):
        kwargs['max_workers']=min(32,max(4,int(control()['cpu'])))
        super().__init__(*args,**kwargs)

def execute(kind,argument=None):
    global STATIC,ORIGINAL_TILE
    stage1c_climate.budget=cached_budget
    if kind=='climate':stage1c_climate.main()
    elif kind=='modis':
        import stage1c_modis as core
        core.budget=cached_budget;core.concurrent.futures.ProcessPoolExecutor=ModisPool;core.main()
    elif kind=='fire':
        import stage1c_auxiliary as core
        from stage1c_fire_tile_runtime import install
        core.budget=cached_budget;install(core);core.run('D8')
    elif kind=='landcover':
        import stage1c_landcover as core
        core.budget=cached_budget;core.concurrent.futures.ProcessPoolExecutor=LandcoverPool;core.main()
    elif kind=='static':
        import stage1c_static_aggregate as core
        STATIC=core;ORIGINAL_TILE=core.one_tile;core.one_tile=cpu_tile;core.budget=cached_budget
        core.concurrent.futures.ProcessPoolExecutor=StaticPool;core.main(argument)

if __name__=='__main__':execute(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else None)
