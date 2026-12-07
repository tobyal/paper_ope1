"""Bounded disjoint production queues sharing global GEE/PC/CPU limits."""
import argparse,concurrent.futures,json,os,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import pandas as pd
from common import ROOT,META,REPORT,save_json,process_lock,hash_file,safe_error
from stage1c_throttle import STATE,control

def climate_block(block):
    env=os.environ.copy();env['FOREST_CLIMATE_BLOCK']=block;env['FOREST_GEE_ENDPOINT']='https://earthengine.googleapis.com'
    log=ROOT/'logs'/('stage1c_climate_'+block+'.log')
    with log.open('a') as out:
        result=subprocess.run([sys.executable,'-u',str(ROOT/'scripts/data_acquisition/stage1c_adaptive_runtime.py'),'climate'],env=env,stdout=out,stderr=subprocess.STDOUT)
    return {'block':block,'exit_code':result.returncode}

def climate():
    state=ROOT/'data/processed/final_research_dataset_v1/quality_control/climate'
    with process_lock(state/'.writer.lock',timeout=1):
        grid=pd.read_parquet(META/'final_dataset_v1/spatial_grid_registry.parquet')
        blocks=sorted({f'r{r//64:02d}_c{c//64:02d}' for r,c in zip(grid.grid_row,grid.grid_col)})
        # At most 24 pending block processes; global leases start at 16 across
        # D2/D4/D6 and can rise to 32, so these are not independent GEE pools.
        results=[]
        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
            for result in pool.map(climate_block,blocks):
                results.append(result);save_json(state/'adaptive_queue_progress.json',{'results':results,'expected_blocks':len(blocks)})
        if any(r['exit_code'] for r in results):raise RuntimeError('Climate workers failed; verified partitions retained')
        if not all((state/'completed_spatial_blocks'/(b+'.json')).exists() for b in blocks):raise ValueError('Climate completion receipts missing')
        save_json(state/'processing_calendar_complete.json',{'status':'PROCESSING_FINISHED_PENDING_NATIONAL_AUDIT','expected_daily_rows':len(grid)*14610,'spatial_blocks':blocks})

def gpp_worker(shard,shards):
    import stage1c_gpp_repair_source as source
    from stage1c_adaptive_runtime import cached_budget
    source.budget=cached_budget;plan=json.loads((source.STATE/'native_plan.json').read_text())
    queue=json.loads((source.STATE/'adaptive_jobs.json').read_text());endpoint='standard' if shard%2==0 else 'highvolume'
    os.environ['FOREST_GEE_ENDPOINT']='https://earthengine.googleapis.com' if endpoint=='standard' else 'https://earthengine-highvolume.googleapis.com'
    source.initialize();lookup={b['block_id']:b for b in plan['blocks']};dates={d['date']:d for d in plan['calendar']};failures=0;done=0
    for index,job in enumerate(queue):
        if index%shards!=shard:continue
        if (source.STATE/'stop_at_checkpoint.request').exists():break
        preferred=control().get('gpp_endpoint')
        if preferred in ['standard','highvolume'] and preferred!=endpoint:
            endpoint=preferred;os.environ['FOREST_GEE_ENDPOINT']='https://earthengine.googleapis.com' if endpoint=='standard' else 'https://earthengine-highvolume.googleapis.com';source.initialize()
        block=lookup[job['block_id']];calendar=[dates[d] for d in job['dates']]
        start=time.monotonic()
        try:
            proof,created=source.acquire(plan,block,calendar);failures=0;done+=1
            measurement=source.STATE/'adaptive_measurements'/(job['key']+'.json')
            record={'key':job['key'],'endpoint':endpoint,'elapsed_seconds':time.monotonic()-start,
              'native_pixel_periods':len(calendar)*block['shape'][0]*block['shape'][1],'network_bytes':proof['network_payload_bytes'] if created else 0,
              'newly_acquired':created,'strict_QA_sha256':proof['strict_QA_sha256'],'sha256':proof['sha256'],'status':'PASS'}
            if created or not measurement.exists():save_json(measurement,record)
            print('ADAPTIVE_GPP_BATCH',shard,done,endpoint,job['key'],created,flush=True)
        except Exception as exc:
            failures+=1;save_json(source.STATE/'adaptive_failures'/(job['key']+'.json'),{'error':safe_error(exc),'type':type(exc).__name__,'endpoint':endpoint})
            if failures>=3 or any(s in str(exc).lower() for s in ['quota','permission','unauthenticated']):raise
    return done

def gpp():
    import stage1c_gpp_repair_source as source
    with process_lock(source.STATE/'.source-writer.lock',timeout=1):
        plan=json.loads((source.STATE/'native_plan.json').read_text());queue=[]
        for b,calendar in source.batches(plan):queue.append({'block_id':b['block_id'],'dates':[d['date'] for d in calendar],
          'key':b['block_id']+'_'+calendar[0]['date']+'_'+calendar[-1]['date']})
        save_json(source.STATE/'adaptive_jobs.json',queue)
        with concurrent.futures.ProcessPoolExecutor(max_workers=4) as pool:list(pool.map(gpp_worker,range(4),[4]*4))
        covered={b['block_id']:set() for b in plan['blocks']}
        for receipt in (source.STATE/'native_batches').glob('*.json'):
            p=json.loads(receipt.read_text())
            if hash_file(ROOT/p['path'])!=p['sha256']:raise ValueError('GPP native source checksum changed')
            if covered[p['block_id']].intersection(p['dates']):raise ValueError('GPP native batch overlaps')
            covered[p['block_id']].update(p['dates'])
        if not all(len(d)==46 for d in covered.values()):raise ValueError('GPP native calendar remains incomplete; checkpoints retained')
        save_json(source.STATE/'source_complete.json',{'status':'NATIVE_SOURCES_VERIFIED','native_plan_sha256':hash_file(source.STATE/'native_plan.json'),'blocks':len(covered),'periods_per_block':46})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pipeline',choices=['climate','gpp']);args=p.parse_args()
    climate() if args.pipeline=='climate' else gpp()
