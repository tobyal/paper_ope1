"""Finite post-run completion of the reviewed 2014 GPP pilot year."""
import concurrent.futures,subprocess,sys,time,psutil
from common import ROOT,LOG

def worker(region):
    with (LOG/f'stage1b_reviewed_gpp_2014_{region}.log').open('w',encoding='utf-8') as stream:
        return subprocess.run([sys.executable,str(ROOT/'scripts/data_acquisition/retry_reviewed_gpp_year.py'),'--region',region],cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT).returncode

if __name__=='__main__':
    # The command is queued after long partitions, but also ensure earlier
    # partitions / auxiliary workers have exited before updating storage I/O.
    while True:
        active=[]
        for process in psutil.process_iter(['pid','name','cmdline']):
            if not (process.info['name'] or '').lower().startswith('python'):continue
            command=' '.join(process.info['cmdline'] or [])
            if any(script in command for script in ['run_modis_partition.py','acquire_pilot_auxiliary.py','retry_reviewed_gpp_year.py']):active.append(process)
        if not active:break
        time.sleep(1)
    from harden_checkpoint_io import run as harden
    harden()
    from harden_pair_checkpoints import run as harden_pairs
    harden_pairs()
    from review_stac_production_versions import activate
    activate()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        result=list(pool.map(worker,['southeast','northeast']))
    if any(result):raise SystemExit('Reviewed GPP workers failed: '+str(result))
