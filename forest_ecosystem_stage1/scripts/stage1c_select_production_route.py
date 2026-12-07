"""Choose from measured unfinished production ranges; preserve all evidence."""
import datetime as dt,fcntl,json,statistics,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import REPORT,save_json
from stage1c_throttle import STATE,control,read_events

def main():
    cfg=control();start=cfg['route_comparison_started_epoch'];end=time.time()
    events=[r for r in read_events(start) if r['service']=='pc' and r['operation']=='range']
    measured={}
    for route in sorted({r['endpoint'] for r in events}):
        rows=[r for r in events if r['endpoint']==route];success=[r for r in rows if r['ok']]
        seconds=sum(r['elapsed'] for r in rows)
        measured[route]={'attempts':len(rows),'success_rate':len(success)/len(rows),
          'retry_attempt_rate':sum(r['attempt']>0 for r in rows)/len(rows),
          'successful_bytes':sum(r['bytes'] for r in success),
          'mean_success_seconds':statistics.mean(r['elapsed'] for r in success) if success else None,
          'p95_success_seconds':sorted(r['elapsed'] for r in success)[int(.95*(len(success)-1))] if success else None,
          'successful_bytes_per_request_second':sum(r['bytes'] for r in success)/seconds if seconds else None,
          'http_429':sum(r['status']==429 for r in rows),
          'errors':{name:sum(r.get('error_type')==name for r in rows) for name in sorted({r['error_type'] for r in rows if 'error_type' in r})}}
    direct=measured.get('direct_production',{});forward=measured.get('verified_server_forward',{})
    if min(direct.get('attempts',0),forward.get('attempts',0))<200:raise RuntimeError('Insufficient production range evidence')
    if not (direct['success_rate']>=.99 and direct['success_rate']>forward['success_rate']):raise RuntimeError('No reliable direct-route advantage; keep comparison')
    result={'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'start_epoch':start,'end_epoch':end,'duration_seconds':end-start,
      'routes':measured,'selected':'direct','fallback':'verified_server_forward',
      'scope':'Actual new production ranges, hash-assigned when new bridge starts; old forward-only bridges overlap. Different bytes and source blocks, not identical-work randomized benchmark.',
      'reason':'Direct route has >=99% success and higher observed reliability; no verified source was re-downloaded for this comparison.',
      'GEE_route_unchanged':True}
    save_json(REPORT/'stage1c_pc_route_comparison.json',result)
    with (STATE/'.control.lock').open('a+b') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);cfg=control();cfg['pc_route_mode']='direct';cfg['pc_route_selected_epoch']=end
        cfg['pc_route_evidence']='reports/stage1c_pc_route_comparison.json'
        cfg['pc']=min(16,cfg['pc_max']);cfg['pc_route_reprobe_reason']='Verified direct-route reliability; re-evaluate initial 16 slots, retain 5-minute pressure feedback'
        save_json(STATE/'control.json',cfg)
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
