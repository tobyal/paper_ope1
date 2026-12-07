"""Switch only this project's fire writer after its next published month."""
import json,os,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,save_json,now

def wait_existing(targets,timeout):
    deadline=time.monotonic()+timeout
    while True:
        alive=[]
        for p in targets:
            try:
                if p.is_running() and p.status()!=psutil.STATUS_ZOMBIE:alive.append(p)
            except psutil.NoSuchProcess:pass
        if not alive or time.monotonic()>=deadline:return alive
        time.sleep(.2)

def main():
    folder=ROOT/'data/processed/final_research_dataset_v1/quality_control/D8/dates'
    old={p.name for p in folder.glob('*.json')};state=META/'performance/guards/fire.json'
    record=json.loads(state.read_text());driver=psutil.Process(record['pid']);guard=driver.parent()
    if str(ROOT)!=driver.cwd() or 'stage1c_adaptive_runtime.py' not in ' '.join(driver.cmdline()) or 'stage1c_guarded_pipeline.py' not in ' '.join(guard.cmdline()):raise RuntimeError('Fire writer identity not confirmed')
    deadline=time.monotonic()+1800
    while time.monotonic()<deadline:
        if not driver.is_running():raise RuntimeError('Fire driver ended before checkpoint handoff')
        new={p.name for p in folder.glob('*.json')}
        if new-old:break
        time.sleep(2)
    else:raise TimeoutError('No new fire checkpoint within 30 minutes; no processes changed')
    children=driver.children(recursive=True);targets=[guard,driver]+children
    identities=[{'pid':p.pid,'create_time':p.create_time()} for p in targets]
    save_json(META/'performance/fire_tile_handoff.json',{'utc':now(),'status':'STOPPING_AT_PUBLISHED_MONTH','published_checkpoint_before_stop':sorted(new-old),'old_processes':identities})
    # Guard first, so it cannot race this deliberate recovery with its own retry.
    for p in targets:
        try:p.terminate()
        except psutil.NoSuchProcess:pass
    alive=wait_existing(targets,10)
    for p in alive:
        try:p.kill()
        except psutil.NoSuchProcess:pass
    if wait_existing(alive,5):raise RuntimeError('Old fire writer did not exit; new writer not launched')
    with (ROOT/'logs/stage1c_fire_tile_handoff_parent.log').open('a') as out:
        process=subprocess.Popen([sys.executable,'-u','scripts/stage1c_guarded_pipeline.py','fire'],cwd=ROOT,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
    save_json(META/'performance/fire_tile_handoff.json',{'utc':now(),'published_checkpoint_before_stop':sorted(new-old),
       'old_processes':identities,'new_supervisor_pid':process.pid,'scientific_driver_unchanged':True,
       'verified_blocks_retained':True,'operation':'Same source tile windows share a COG handle; original one_burn and checkpoint identities retained'})
    print('FIRE_TILE_HANDOFF_STARTED',process.pid,flush=True)

if __name__=='__main__':main()
