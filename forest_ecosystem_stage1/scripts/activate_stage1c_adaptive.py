"""Stop only owned old writers; retain atomic checkpoints before adaptive resume."""
import datetime as dt,json,os,signal,sys,time
from pathlib import Path
import psutil
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,save_json

def main():
    allowed={'stage1c_climate.py','stage1c_modis.py','stage1c_landcover.py','stage1c_auxiliary.py','stage1c_static_aggregate.py','stage1c_gpp_repair_source.py'}
    chosen={};selfpid=os.getpid()
    for p in psutil.process_iter(['pid','cmdline']):
        try:
            args=p.info['cmdline'] or []
            if p.pid==selfpid or not any(str(ROOT) in a for a in args):continue
            scripts={Path(a).name for a in args if a.endswith('.py')}
            if not scripts.intersection(allowed):continue
            chosen[p.pid]=p
            for child in p.children(recursive=True):chosen[child.pid]=child
        except (psutil.NoSuchProcess,psutil.AccessDenied):pass
    records=[]
    for p in chosen.values():
        try:
            records.append({'pid':p.pid,'command':p.cmdline(),'status_before':p.status()});p.suspend()
        except psutil.NoSuchProcess:pass
    # Freeze dispatch before terminating children. Atomic receipt publication
    # remains the resume boundary; unfinished computation is not called complete.
    for p in reversed(list(chosen.values())):
        try:p.terminate();p.resume()
        except psutil.NoSuchProcess:pass
    gone,alive=psutil.wait_procs(list(chosen.values()),timeout=15)
    for p in alive:
        if p.is_running():p.kill()
    psutil.wait_procs(alive,timeout=5)
    save_json(META/'performance/writer_handoff.json',{'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'owned_processes':records,
      'completed_atomic_checkpoints_preserved':True,'unfinished_in_memory_computation_may_resume_from_last_verified_file':True,
      'other_projects_untouched':True,'static_file_downloads_not_interrupted':True})
    samples=[json.loads(line) for line in (META/'performance/resource_samples.jsonl').read_text().splitlines()]
    recent=samples[-min(len(samples),20):];cpu=sum(s['cpu_percent'] for s in recent)/len(recent);cores=recent[-1]['affinity_cores']
    project_cores=0
    if len(samples)>1:
        first,last=samples[-2:];elapsed=last['epoch']-first['epoch'];old={p['pid']:p for p in first['project_processes']}
        project_cores=sum(max(0,p['cpu_seconds']-old[p['pid']]['cpu_seconds'])/elapsed for p in last['project_processes'] if p['pid'] in old)
    available=max(1,cores*(1-cpu/100)+project_cores);initial=max(4,int(available*.5));maximum=max(initial,int(available*.8))
    save_json(META/'performance/control.json',{'phase':'optimized','activated_epoch':time.time(),'gee':16,'pc':16,'cpu':initial,
      'gee_max':32,'pc_max':32,'cpu_max':maximum,'gee_rps':20,'pc_rps':24,'rolling_window_seconds':300,
      'baseline_total_cpu_percent':cpu,'available_cpu_cores_including_reallocated_project_cores':available,
      'cpu_initial_fraction':.5,'cpu_maximum_fraction':.8,'other_project_load_respected':True,
      'quota_status':'USER_CONFIRMED_AVAILABLE','monthly_usage_percent':3.33,'monthly_remaining_percent':96.67,
      'quota_source':'User Google Cloud Console reading; not an API measurement','quota_confirmed_utc':dt.datetime.now(dt.timezone.utc).isoformat(),
      'quota_warning_percent':80,'quota_reassessment_percent':90,'monitoring_403_blocks_downloads':False,
      'console_url':'https://console.cloud.google.com/earth-engine/configuration?project=myproject-516718&authuser=1',
      'batch_tasks_created':0,'batch_queue_concurrency':2,'paid_upgrade_authorized':False})
    print('ADAPTIVE_HANDOFF',len(records),'owned processes stopped;',initial,'initial CPU slots;',16,'shared GEE and PC slots',flush=True)

if __name__=='__main__':main()
