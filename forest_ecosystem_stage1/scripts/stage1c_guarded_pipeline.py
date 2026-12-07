"""Bounded network-only resumption; integrity/quota/authentication failures stop."""
import argparse,json,os,re,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,save_json,process_lock,safe_error
COMMANDS={'landcover':['scripts/data_acquisition/stage1c_adaptive_runtime.py','landcover'],
 'modis':['scripts/data_acquisition/stage1c_adaptive_runtime.py','modis'],'fire':['scripts/data_acquisition/stage1c_adaptive_runtime.py','fire'],
 'climate':['scripts/stage1c_adaptive_production.py','climate'],'gpp':['scripts/stage1c_gpp_dynamic_queue.py'],
 'gpp_aggregate':['scripts/data_acquisition/stage1c_gpp_repair_aggregate.py']}

def classify_failure(error):
    """Recognize bounded range timeouts without retrying integrity/access failures."""
    if re.search(r'checksum|changed|mismatch|corrupt|duplicate|overlap|geometry|affine|exceeds forest|quota|permission|unauthenticated|invalid_scope',error,re.I):
        return 'INTEGRITY_OR_ACCESS_FAILURE'
    if re.search(r'ConnectionError|ProxyError|Connection reset|Connection aborted|timed out|Timeout|HTTP.*50[234]|Too Many Requests|Native source range body exceeded bounded wall time',error,re.I):
        return 'TRANSIENT_NETWORK_FAILURE'
    return 'UNCLASSIFIED_FAILURE'

def main(role,max_resumes=3):
    folder=META/'performance/guards';folder.mkdir(parents=True,exist_ok=True)
    with process_lock(folder/('.'+role+'.lock'),timeout=1):
        for attempt in range(max_resumes+1):
            path=ROOT/'logs'/f'stage1c_guarded_{role}_{int(time.time())}.log';started=time.time()
            with path.open('w') as out:
                process=subprocess.Popen([sys.executable,'-u',*COMMANDS[role]],cwd=ROOT,stdout=out,stderr=subprocess.STDOUT)
                save_json(folder/(role+'.json'),{'status':'RUNNING','pid':process.pid,'attempt':attempt,'log':str(path.relative_to(ROOT)),'started_epoch':started})
                code=process.wait()
            if code==0:
                save_json(folder/(role+'.json'),{'status':'DRIVER_FINISHED_PENDING_DATA_ACCEPTANCE','attempt':attempt,'log':str(path.relative_to(ROOT))});return
            error=path.read_text(errors='replace')[-8000:]
            q=ROOT/'data/processed/final_research_dataset_v1/quality_control'
            progress={'modis':q/'modis/progress.json','fire':q/'D8/progress.json'}.get(role)
            if progress and progress.exists() and progress.stat().st_mtime>=started:
                details=json.loads(progress.read_text()).get('errors',[])
                error+='\n'+json.dumps(details)
            failure_class=classify_failure(error)
            state='WAITING_FOR_BOUNDED_NETWORK_RETRY' if failure_class=='TRANSIENT_NETWORK_FAILURE' and attempt<max_resumes else 'STOPPED_REQUIRES_INSPECTION'
            save_json(folder/(role+'.json'),{'status':state,'attempt':attempt,'exit_code':code,'log':str(path.relative_to(ROOT)),
              'failure_class':failure_class,'error':safe_error(error[-2000:]),'verified_checkpoints_preserved':True,'automatic_retry_limit':max_resumes})
            if state!='WAITING_FOR_BOUNDED_NETWORK_RETRY':return
            time.sleep([30,120,300][attempt])

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('role',choices=COMMANDS);parser.add_argument('--max-resumes',type=int,choices=range(4),default=3)
    args=parser.parse_args();main(args.role,args.max_resumes)
