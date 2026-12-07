"""Bounded completion-driven GPP scheduling; original native acquisition unchanged."""
import concurrent.futures,json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,save_json,hash_file,process_lock,safe_error
from stage1c_throttle import control
import stage1c_gpp_repair_source as source
PLAN=None;BLOCKS=None;DATES=None;ENDPOINT=None

def initialize_worker():
    global PLAN,BLOCKS,DATES,ENDPOINT
    from stage1c_adaptive_runtime import cached_budget
    source.budget=cached_budget;PLAN=json.loads((source.STATE/'native_plan.json').read_text())
    BLOCKS={b['block_id']:b for b in PLAN['blocks']};DATES={d['date']:d for d in PLAN['calendar']}
    ENDPOINT=control().get('gpp_endpoint','standard')
    os.environ['FOREST_GEE_ENDPOINT']='https://earthengine-highvolume.googleapis.com' if ENDPOINT=='highvolume' else 'https://earthengine.googleapis.com'
    source.initialize()

def run_job(job):
    block=BLOCKS[job['block_id']];calendar=[DATES[d] for d in job['dates']];started=time.monotonic()
    try:
        proof,created=source.acquire(PLAN,block,calendar)
        record={'key':job['key'],'endpoint':ENDPOINT,'elapsed_seconds':time.monotonic()-started,
          'native_pixel_periods':len(calendar)*block['shape'][0]*block['shape'][1],
          'network_bytes':proof['network_payload_bytes'] if created else 0,'newly_acquired':created,
          'strict_QA_sha256':proof['strict_QA_sha256'],'sha256':proof['sha256'],'status':'PASS','scheduler':'bounded_completion_queue_v1'}
        measurement=source.STATE/'adaptive_measurements'/(job['key']+'.json')
        if created or not measurement.exists():save_json(measurement,record)
        return {'key':job['key'],'status':'PASS','created':created,'worker_pid':os.getpid()}
    except Exception as exc:
        result={'key':job['key'],'status':'FAILED','error':safe_error(exc),'type':type(exc).__name__,'endpoint':ENDPOINT}
        save_json(source.STATE/'adaptive_failures'/(job['key']+'.json'),result);return result

def verify_sources(plan):
    covered={b['block_id']:set() for b in plan['blocks']};expected={d['date'] for d in plan['calendar']}
    for receipt in (source.STATE/'native_batches').glob('*.json'):
        p=json.loads(receipt.read_text())
        if hash_file(ROOT/p['path'])!=p['sha256']:raise ValueError('GPP native source checksum changed')
        if covered[p['block_id']].intersection(p['dates']):raise ValueError('GPP native batch overlaps')
        covered[p['block_id']].update(p['dates'])
    if not all(d==expected for d in covered.values()):raise ValueError('GPP native calendar incomplete; checkpoints preserved')
    save_json(source.STATE/'source_complete.json',{'status':'NATIVE_SOURCES_VERIFIED','native_plan_sha256':hash_file(source.STATE/'native_plan.json'),
      'blocks':len(covered),'periods_per_block':len(expected),'scheduler':'bounded_completion_queue_v1'})

def main():
    with process_lock(source.STATE/'.source-writer.lock',timeout=1):
        # Only the old source writer's safe-stop marker is cleared, after acquiring ownership.
        marker=source.STATE/'stop_at_checkpoint.request'
        if marker.exists():marker.unlink()
        plan=json.loads((source.STATE/'native_plan.json').read_text());jobs=[];reused=0
        for block,calendar in source.batches(plan):
            key=block['block_id']+'_'+calendar[0]['date']+'_'+calendar[-1]['date']
            if (source.STATE/'native_batches'/(key+'.json')).exists():source.acquire(plan,block,calendar);reused+=1;continue
            jobs.append({'block_id':block['block_id'],'dates':[d['date'] for d in calendar],'key':key})
        save_json(source.STATE/'dynamic_jobs.json',{'workers':8,'maximum_pending_jobs':16,'verified_reused_batches':reused,'jobs':jobs})
        # Refresh once in the parent; forked workers inherit a valid in-memory
        # credential object instead of bursting eight OAuth refresh requests.
        initialize_worker()
        iterator=iter(jobs);pending={};done=0;failures=[];stopped=False
        with concurrent.futures.ProcessPoolExecutor(max_workers=8,initializer=initialize_worker) as pool:
            while True:
                if marker.exists():stopped=True
                while not stopped and len(pending)<16:
                    job=next(iterator,None)
                    if job is None:break
                    pending[pool.submit(run_job,job)]=job
                if not pending:break
                finished,_=concurrent.futures.wait(pending,return_when=concurrent.futures.FIRST_COMPLETED)
                for future in finished:
                    job=pending.pop(future);result=future.result()
                    if result['status']!='PASS':failures.append(result);stopped=True
                    else:done+=1
                    save_json(source.STATE/'dynamic_progress.json',{'status':'DRAINING' if stopped else 'RUNNING','new_batches_verified':done,
                      'pending_jobs':len(pending),'expected_new_batches':len(jobs),'reused_batches':reused,'failures':failures,'last_result':result})
                    print('DYNAMIC_GPP_BATCH',done,len(jobs),result,flush=True)
        if failures:raise RuntimeError('GPP source batch failed after bounded transport retries; checkpoints retained')
        if stopped:return
        verify_sources(plan);print('GPP_NATIVE_CALENDAR_COMPLETE',len(plan['blocks']),len(plan['calendar']),flush=True)

if __name__=='__main__':main()
