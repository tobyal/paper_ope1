"""Resume only stopped unfinished queues after validated timeout repairs."""
import datetime as dt,fcntl,json,os,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,REPORT,save_json,hash_file,process_lock
from stage1c_throttle import STATE,control
from stage1c_signing_client import command

def main():
    with process_lock(STATE/'.timeout-recovery-launch.lock',timeout=1):
        proof=json.loads((REPORT/'stage1c_timeout_recovery.json').read_text())
        expected={k:hash_file(ROOT/'scripts/data_acquisition'/name) for k,name in [('driver','stage1c_modis.py'),('transport','stage1c_stream.py'),
          ('bridge','stage1c_process_bridge.py'),('bridge_worker','stage1c_http_bridge_worker.py')]}
        if proof['status']!='PASS' or proof['implementation']!=expected:raise ValueError('Recovery compatibility gate missing')
        current=[]
        for p in psutil.process_iter(['pid','cmdline']):
            try:
                args=p.info['cmdline'] or []
                if Path(p.cwd())==ROOT and ('stage1c_gpp_repair_aggregate.py' in ' '.join(args) or
                     any(role in args for role in ['modis','fire','gpp_aggregate']) and any('stage1c_' in a for a in args)):
                    current.append(p.pid)
            except (psutil.NoSuchProcess,psutil.AccessDenied):pass
        if current:raise RuntimeError('Existing production owners are still active: '+str(current))
        stats=command({'action':'stats'})
        with (STATE/'.control.lock').open('a+b') as handle:
            fcntl.flock(handle,fcntl.LOCK_EX);cfg=control();cfg['pc']=16;cfg['pc_reserved_metadata_slots']=1;cfg['pc_route_mode']='direct'
            cfg['timeout_recovery_epoch']=time.time();cfg['timeout_recovery_evidence']='reports/stage1c_timeout_recovery.json'
            save_json(STATE/'control.json',cfg)
        records=[]
        for role in ['modis','fire','gpp_aggregate']:
            path=ROOT/'logs'/f'stage1c_recovered_{role}_parent.log';env=os.environ.copy();env['FOREST_COG_PROXY']='http://127.0.0.1:17892'
            with path.open('a') as out:
                p=subprocess.Popen([sys.executable,'-u','scripts/stage1c_guarded_pipeline.py',role,'--max-resumes','3'],cwd=ROOT,env=env,
                  stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
            records.append({'role':role,'supervisor_pid':p.pid,'parent_log':str(path.relative_to(ROOT))})
        save_json(STATE/'timeout_recovery_execution.json',{'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'roles':records,
          'existing_checkpoints_verified':proof['retained_checkpoint_counts'],'signing_stats_at_start':stats,'new_source_products':False,
          'completed_climate_landcover_static_sif_not_restarted':True})
        print(json.dumps(records,indent=2),flush=True)

if __name__=='__main__':main()
