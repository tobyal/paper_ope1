"""Small live status from real receipts, process state and request events."""
import collections,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,REPORT,save_json,now
from stage1c_throttle import read_events,control

def main():
    q=ROOT/'data/processed/final_research_dataset_v1/quality_control';stamp=time.time()
    counts={name:len(list((q/folder).glob('*.json'))) for name,folder in
        [('ecological_dates','modis/date_receipts'),('fire_months','D8/dates'),('gpp_repaired_dates','gpp_repair_2014/date_receipts')]}
    guards={p.stem:json.loads(p.read_text()) for p in (META/'performance/guards').glob('*.json')}
    for value in guards.values():
        pid=value.get('pid');value['pid_alive']=bool(pid and psutil.pid_exists(pid))
    events=read_events(stamp-300);routes={}
    for key in sorted({(r['operation'],r['endpoint']) for r in events}):
        items=[r for r in events if (r['operation'],r['endpoint'])==key];success=[r for r in items if r['ok']]
        routes['/'.join(key)]={'attempts':len(items),'successes':len(success),'retry_attempts':sum(r['attempt']>0 for r in items),
           'successful_payload_bytes':sum(r['bytes'] for r in success),'mean_success_seconds':sum(r['elapsed'] for r in success)/len(success) if success else None,
           'http_429':sum(r['status']==429 for r in items)}
    progress={}
    for label,path in [('ecology',q/'modis/progress.json'),('fire',q/'D8/progress.json')]:
        if path.exists():progress[label]=json.loads(path.read_text())
    result={'utc':now(),'counts':counts,'guards':guards,'progress':progress,'last_300s_transport':routes,
       'route':control()['pc_route_mode'],'cpu_percent':psutil.cpu_percent(interval=1),'memory_available_gib':psutil.virtual_memory().available/1024**3,
       'disk_free_gib':psutil.disk_usage(ROOT).free/1024**3,'dataset_frozen':json.loads((META/'final_dataset_v1/dataset_version.json').read_text()).get('frozen',False)}
    save_json(REPORT/'stage1c_recovery_live_status.json',result);print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
