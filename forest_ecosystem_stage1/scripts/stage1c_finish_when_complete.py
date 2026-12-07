"""Supervise the already-authorized final audit, without another download queue."""
import json,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,REPORT,save_json,process_lock,now
from stage1c_final_acceptance import preflight

def main():
    state=META/'performance/final_acceptance_supervisor.json'
    with process_lock(META/'performance/.final-acceptance-supervisor.lock',timeout=1):
        while True:
            version=json.loads((META/'final_dataset_v1/dataset_version.json').read_text())
            if version.get('frozen'):
                save_json(state,{'utc':now(),'status':'FROZEN','dataset_status':version['status']});return
            pending=preflight();active=[]
            for p in psutil.process_iter(['pid','cmdline','status']):
                try:
                    args=' '.join(p.info['cmdline'] or [])
                    if Path(p.cwd())==ROOT and p.info['status']!=psutil.STATUS_ZOMBIE and ('stage1c_quality_audit.py' in args or
                       'stage1c_adaptive_runtime.py modis' in args or 'stage1c_adaptive_runtime.py fire' in args or 'stage1c_gpp_repair_aggregate.py' in args):active.append(p.pid)
                except (psutil.AccessDenied,psutil.NoSuchProcess):pass
            save_json(state,{'utc':now(),'status':'WAITING_FOR_PRODUCTION_AND_QA','pending_counts':{k:len(v) for k,v in pending.items()},'active_producers_or_audits':active})
            if not any(pending.values()) and not active:break
            time.sleep(45)
        log=ROOT/'logs/stage1c_final_acceptance.log'
        with log.open('a') as out:
            result=subprocess.run([sys.executable,'-u','scripts/stage1c_final_acceptance.py'],cwd=ROOT,stdout=out,stderr=subprocess.STDOUT)
        version=json.loads((META/'final_dataset_v1/dataset_version.json').read_text())
        save_json(state,{'utc':now(),'status':'FROZEN' if result.returncode==0 and version.get('frozen') else 'ACCEPTANCE_REQUIRES_INSPECTION',
            'exit_code':result.returncode,'log':str(log.relative_to(ROOT)),'dataset_status':version['status']})

if __name__=='__main__':main()
