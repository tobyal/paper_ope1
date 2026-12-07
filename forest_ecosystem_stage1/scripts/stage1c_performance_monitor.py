"""Read-only production sampling; rates are measured, never inferred from plans."""
import argparse,datetime as dt,json,os,sys,time,sqlite3
from pathlib import Path
import psutil,pyarrow.parquet as pq
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,save_json
OUT=META/'performance';BASE=ROOT/'data/processed/final_research_dataset_v1'

def inventory():
    rows={};parts={}
    for table in ['climate_daily','hydrology_pentad','ecological_timeseries','forest_annual_attributes','disturbance_history','sif_validation']:
        paths=list((BASE/table).rglob('*.parquet'));rows[table]=sum(pq.ParquetFile(p).metadata.num_rows for p in paths);parts[table]=len(paths)
    return {'published_rows':rows,'published_partitions':parts,
      'modis_blocks':len(list((BASE/'quality_control/modis/block_checkpoints').glob('*/*/*.json'))),
      'gpp_native_batches':len(list((BASE/'quality_control/gpp_repair_2014/native_batches').glob('*.json'))),
      'D7_map_tiles':len(list((BASE/'quality_control/static_aggregation/D7/tiles').glob('*/*.json'))),
      'D9_map_tiles':len(list((BASE/'quality_control/static_aggregation/D9/tiles').glob('*/*.json')))}

def processes():
    result=[]
    for p in psutil.process_iter(['pid','ppid','cmdline','memory_info','cpu_times','num_threads']):
        try:
            a=p.info;cmd=' '.join(a['cmdline'] or [])
            if 'python' not in cmd:continue
            if str(ROOT) not in cmd and Path(p.cwd())!=ROOT:continue
            c=a['cpu_times'];m=a['memory_info'];result.append({'pid':a['pid'],'ppid':a['ppid'],'cpu_seconds':c.user+c.system,'rss_bytes':m.rss,
              'threads':a['num_threads'],'script':next((Path(v).name for v in a['cmdline'] if v.endswith('.py')),'unknown'),
              'role':next((v for v in a['cmdline'] if v in ['climate','modis','fire','landcover','static','gpp','D7','D9']),None)})
        except (psutil.NoSuchProcess,psutil.AccessDenied):pass
    return result

def snapshot():
    mem=psutil.virtual_memory();disk=psutil.disk_usage(ROOT)
    config=OUT/'control.json';phase=json.loads(config.read_text()).get('phase','baseline') if config.exists() else 'baseline'
    return {'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'epoch':time.time(),'phase':phase,'logical_cores':psutil.cpu_count(),
      'physical_cores':psutil.cpu_count(logical=False),'affinity_cores':len(psutil.Process().cpu_affinity()),'cpu_percent':psutil.cpu_percent(),
      'cpu_times':psutil.cpu_times()._asdict(),'memory_total_bytes':mem.total,'memory_available_bytes':mem.available,'disk_free_bytes':disk.free,
      'disk_io':{k:v._asdict() for k,v in psutil.disk_io_counters(perdisk=True).items() if k in ['sda','sdb','sdc','nvme0n1']},
      'network_io':{k:v._asdict() for k,v in psutil.net_io_counters(pernic=True).items()},'project_processes':processes(),
      'inventory':inventory()}

def main(seconds):
    OUT.mkdir(parents=True,exist_ok=True);end=time.monotonic()+seconds if seconds else float('inf')
    while time.monotonic()<end:
        record=snapshot()
        with (OUT/'resource_samples.jsonl').open('a') as out:out.write(json.dumps(record)+'\n')
        save_json(OUT/'latest_resource_sample.json',record)
        print('PERFORMANCE_SAMPLE',record['phase'],record['cpu_percent'],record['memory_available_bytes']//1024**3,record['inventory']['published_partitions'],flush=True)
        time.sleep(15)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',type=int,default=0);main(parser.parse_args().seconds)
