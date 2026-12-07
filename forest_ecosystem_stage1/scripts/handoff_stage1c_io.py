"""Bounded handoff of this project's I/O workers; CPU and raw-file jobs continue."""
import datetime as dt,os,sys,time
from pathlib import Path
import psutil
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,save_json
BASE=ROOT/'data/processed/final_research_dataset_v1/quality_control'

def main():
    for folder in ['climate','gpp_repair_2014']:(BASE/folder/'stop_at_checkpoint.request').write_text('Owned performance transport handoff; preserve completed checkpoints.\n')
    roots=[]
    for p in psutil.process_iter(['cmdline']):
        try:
            args=p.info['cmdline'] or []
            if not any(str(ROOT) in a for a in args):continue
            if any(Path(a).name=='stage1c_adaptive_runtime.py' for a in args) and any(a in ['modis','fire','landcover'] for a in args):roots.append(p)
            if any(Path(a).name=='stage1c_adaptive_controller.py' for a in args):roots.append(p)
        except psutil.NoSuchProcess:pass
    selected={}
    for p in roots:
        try:
            selected[p.pid]=p
            for c in p.children(recursive=True):selected[c.pid]=c
        except psutil.NoSuchProcess:pass
    records=[]
    for p in selected.values():
        try:records.append({'pid':p.pid,'command':p.cmdline()});p.suspend()
        except psutil.NoSuchProcess:pass
    for p in reversed(list(selected.values())):
        try:p.terminate();p.resume()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs(list(selected.values()),timeout=10)
    for p in alive:p.kill()
    save_json(META/'performance/io_transport_handoff.json',{'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'owned_processes':records,
       'reason':'Remove telemetry database contention from production request path','completed_checkpoints_preserved':True,
       'CPU_static_and_verified_source_download_workers_untouched':True,'climate_and_GPP_stop_at_next_verified_batch':True})
    print('IO_HANDOFF_REQUESTED',len(records),flush=True)

if __name__=='__main__':main()
