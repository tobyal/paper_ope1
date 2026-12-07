"""Read-only live watcher; stops promptly for a failed queue or final freeze."""
import json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,now

def main():
    q=ROOT/'data/processed/final_research_dataset_v1/quality_control'
    while True:
        version=json.loads((META/'final_dataset_v1/dataset_version.json').read_text())
        counts={name:len(list((q/folder).glob('*.json'))) for name,folder in [('eco','modis/date_receipts'),('fire','D8/dates'),('GPP2014','gpp_repair_2014/date_receipts')]}
        alerts=[]
        for role in ['modis','fire','gpp_aggregate']:
            path=META/'performance/guards'/(role+'.json')
            if not path.exists():alerts.append(role+':MISSING_GUARD');continue
            record=json.loads(path.read_text());status=record['status']
            if status=='STOPPED_REQUIRES_INSPECTION':alerts.append(role+':'+status)
            if status=='RUNNING':
                try:
                    p=psutil.Process(record['pid'])
                    if p.status()==psutil.STATUS_ZOMBIE or abs(p.create_time()-record['started_epoch'])>10:alerts.append(role+':STALE_RUNNING_STATE')
                except psutil.NoSuchProcess:alerts.append(role+':PROCESS_EXITED')
                progress={'modis':q/'modis/progress.json','fire':q/'D8/progress.json','gpp_aggregate':q/'gpp_repair_2014/ecology_progress.json'}[role]
                stamp=max(record.get('started_epoch',0),progress.stat().st_mtime if progress.exists() else 0)
                if time.time()-stamp>1200:alerts.append(role+':NO_CHECKPOINT_PROGRESS_FOR_20_MINUTES')
        for name in ['stage1c_quality_audit_recovery.log','stage1c_completed_tables_audit.log','stage1c_final_acceptance.log',
                     'stage1c_quality_audit_after_fire_20261206.log','stage1c_ecological_numerics_after_runtime_change.log']:
            path=ROOT/'logs'/name
            if path.exists():
                with path.open('rb') as f:f.seek(max(0,path.stat().st_size-4000));tail=f.read().decode(errors='replace')
                if 'Traceback (most recent call last)' in tail:alerts.append(name+':AUDIT_ERROR')
        print(json.dumps({'utc':now(),**counts,'frozen':version.get('frozen',False),'alerts':alerts}),flush=True)
        if alerts or version.get('frozen'):return
        time.sleep(45)

if __name__=='__main__':main()
