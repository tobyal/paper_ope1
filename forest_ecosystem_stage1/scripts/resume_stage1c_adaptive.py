"""Resume verified queues after the telemetry/proxy handoff, without CPU restart."""
import fcntl,json,os,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,save_json,hash_file
from stage1c_throttle import STATE,control

def main():
    q=ROOT/'data/processed/final_research_dataset_v1/quality_control'
    gate=json.loads((q/'modis/implementation_compatibility.json').read_text())
    if gate['status']!='PASS' or gate['implementation']['transport']!=hash_file(ROOT/'scripts/data_acquisition/stage1c_stream.py'):raise ValueError('Current transport gate missing')
    for folder in ['climate','gpp_repair_2014']:
        marker=q/folder/'stop_at_checkpoint.request'
        if marker.exists():
            if 'performance transport handoff' not in marker.read_text():raise ValueError('Stop marker ownership mismatch')
            marker.unlink()
    with (STATE/'.control.lock').open('a+b') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);cfg=control();cfg['optimization_iteration2_epoch']=time.time()
        cfg['transport_revision']='fcntl_limits_per_process_append_only_telemetry';cfg['google_console_authuser']=1
        cfg['console_link']='[GEE 控制台](https://console.cloud.google.com/earth-engine/configuration?project=myproject-516718&authuser=1)'
        save_json(STATE/'control.json',cfg)
    jobs=[('climate',['scripts/stage1c_adaptive_production.py','climate']),('gpp',['scripts/stage1c_gpp_dynamic_queue.py']),
      ('landcover',['scripts/data_acquisition/stage1c_adaptive_runtime.py','landcover']),('modis',['scripts/data_acquisition/stage1c_adaptive_runtime.py','modis']),
      ('fire',['scripts/data_acquisition/stage1c_adaptive_runtime.py','fire']),('controller',['scripts/stage1c_adaptive_controller.py'])]
    records=[]
    for name,arguments in jobs:
        env=os.environ.copy();env['FOREST_COG_PROXY']='http://127.0.0.1:17892'
        log=ROOT/'logs'/('stage1c_adaptive_v2_'+name+'.log')
        with log.open('a') as out:
            p=subprocess.Popen([sys.executable,'-u',*arguments],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        records.append({'name':name,'pid':p.pid,'log':str(log.relative_to(ROOT))})
    save_json(STATE/'resumed_workers.json',records);print(json.dumps(records,indent=2),flush=True)

if __name__=='__main__':main()
