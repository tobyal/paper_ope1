import fcntl,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import REPORT,save_json
from stage1c_throttle import STATE,control
gate=json.loads((REPORT/'stage1c_signing_cache_gate.json').read_text())
if gate['status']!='PASS' or gate['remote_signature_requests']>1:raise ValueError('Shared signing cache not verified')
with (STATE/'.control.lock').open('a+b') as handle:
    fcntl.flock(handle,fcntl.LOCK_EX);cfg=control();cfg['pc']=16;cfg['pc_rps']=24
    cfg['shared_signing_activated_epoch']=time.time();cfg['pc_signing_cache']='private Unix socket, RAM only, verified 32 client calls / 1 upstream signing request'
    cfg['optimization_iteration3_epoch']=time.time();cfg['pc_concurrency_reset_reason']='Verified signature-cache fix removes duplicated metadata requests; Range success independently measured'
    save_json(STATE/'control.json',cfg)
print('SHARED_SIGNING_ACTIVE_PC_LIMIT_16',flush=True)
