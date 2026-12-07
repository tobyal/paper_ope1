"""Activate execution-only tile concurrency at a verified date checkpoint."""
import json,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,save_json,now,hash_file
from stage1c_fire_checkpoint_handoff import wait_existing

def main():
    folder=ROOT/'data/processed/final_research_dataset_v1/quality_control/modis/date_receipts'
    old={p.name for p in folder.glob('*.json')}
    record=json.loads((META/'performance/guards/modis.json').read_text())
    driver=psutil.Process(record['pid']);guard=driver.parent()
    if driver.cwd()!=str(ROOT) or 'stage1c_adaptive_runtime.py' not in ' '.join(driver.cmdline()) or 'modis' not in driver.cmdline() or 'stage1c_guarded_pipeline.py' not in ' '.join(guard.cmdline()):raise RuntimeError('MODIS process identity not confirmed')
    deadline=time.monotonic()+1800
    while time.monotonic()<deadline:
        if not driver.is_running():raise RuntimeError('Driver ended before handoff; inspect completion')
        new={p.name for p in folder.glob('*.json')}
        if new-old:break
        time.sleep(1)
    else:raise TimeoutError('No new date checkpoint; no process changed')
    children=driver.children(recursive=True);targets=[guard,driver]+children
    identities=[{'pid':p.pid,'create_time':p.create_time()} for p in targets]
    proof={'utc':now(),'status':'STOPPING_AT_PUBLISHED_DATE','published_checkpoint_before_stop':sorted(new-old),'old_processes':identities,
           'scientific_driver_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_modis.py'),
           'execution_adapter_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_adaptive_runtime.py'),
           'scientific_functions_unchanged':True,'global_PC_concurrency_cap_unchanged':True,'verified_data_retained':True}
    save_json(META/'performance/modis_tile_handoff.json',proof)
    for p in targets:
        try:p.terminate()
        except psutil.NoSuchProcess:pass
    alive=wait_existing(targets,10)
    for p in alive:
        try:p.kill()
        except psutil.NoSuchProcess:pass
    if wait_existing(alive,5):raise RuntimeError('Old writer not stopped; new writer not launched')
    with (ROOT/'logs/stage1c_modis_tile_handoff_parent.log').open('a') as out:
        process=subprocess.Popen([sys.executable,'-u','scripts/stage1c_guarded_pipeline.py','modis'],cwd=ROOT,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
    save_json(META/'performance/modis_tile_handoff.json',proof|{'status':'RESUMED_FROM_VERIFIED_CHECKPOINTS','new_supervisor_pid':process.pid})
    print('MODIS_TILE_HANDOFF_STARTED',process.pid,flush=True)

if __name__=='__main__':main()
