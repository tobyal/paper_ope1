"""Change transport only, under the shared control lock; never touches data."""
import argparse,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import process_lock,save_json,now
from stage1c_throttle import STATE,control

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['direct','forward','compare'])
    parser.add_argument('--reason',required=True)
    parser.add_argument('--rps',type=int,choices=range(1,33))
    args=parser.parse_args()
    with process_lock(STATE/'.control.lock'):
        cfg=control()
        if cfg.get('pc_route_mode')!=args.mode:cfg.update(pc_route_mode=args.mode,pc_route_change_utc=now(),pc_route_reason=args.reason)
        if args.rps is not None:
            trial={'utc':now(),'from_rps':cfg['pc_rps'],'to_rps':args.rps,'reason':args.reason,
                'concurrency_cap_unchanged':cfg['pc'],'before_feedback':__import__('json').loads((STATE/'latest_feedback.json').read_text())}
            save_json(STATE/'pc_rate_trial.json',trial)
            with (STATE/'pc_rate_trial_history.jsonl').open('a') as history:history.write(__import__('json').dumps(trial)+'\n')
            cfg.update(pc_rps=args.rps,pc_rate_change_utc=now(),pc_rate_reason=args.reason)
        save_json(STATE/'control.json',cfg)
    print('PC_ROUTE_APPLIED',args.mode,flush=True)
