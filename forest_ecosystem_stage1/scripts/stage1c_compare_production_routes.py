"""Compare routes on disjoint unfinished native ranges; no extra source download."""
import fcntl,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import save_json,REPORT
from stage1c_throttle import STATE,control,read_events
with (STATE/'.control.lock').open('a+b') as handle:
    fcntl.flock(handle,fcntl.LOCK_EX);cfg=control()
    cfg['pc_route_mode']='compare';cfg['route_comparison_started_epoch']=time.time()
    save_json(STATE/'control.json',cfg)
print('LIVE_PRODUCTION_RANGE_ROUTE_COMPARISON_STARTED',flush=True)
