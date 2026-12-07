"""Measure host disk pressure and this project's observed physical I/O only."""
import collections,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,REPORT,save_json,now

def process_io():
    rows={}
    for p in psutil.process_iter(['pid','create_time','cmdline']):
        try:
            if Path(p.cwd())!=ROOT:continue
            args=p.info['cmdline'] or []
            if not any('python' in x for x in args[:1]):continue
            role=next((Path(x).name for x in args if x.endswith('.py')),'unknown')
            cpu=p.cpu_times();io=p.io_counters()
            rows[(p.pid,p.info['create_time'])]={'role':role,'read':io.read_bytes,'write':io.write_bytes,
                'read_chars':io.read_chars,'write_chars':io.write_chars,'cpu':cpu.user+cpu.system}
        except (psutil.AccessDenied,psutil.NoSuchProcess):pass
    return rows

def weighted_queue():
    for line in Path('/proc/diskstats').read_text().splitlines():
        fields=line.split()
        if fields[2]=='sdb':return int(fields[13])
    raise RuntimeError('Project disk sdb absent')

def main():
    started=time.time();disk0=psutil.disk_io_counters(perdisk=True)['sdb'];q0=weighted_queue();cpu0=psutil.cpu_times()
    previous=process_io();totals=collections.defaultdict(lambda:collections.defaultdict(float))
    for _ in range(15):
        time.sleep(2);current=process_io()
        for key,row in current.items():
            before=previous.get(key)
            if before is None and key[1]<started:continue
            for metric in ['read','write','read_chars','write_chars','cpu']:
                totals[row['role']][metric]+=max(0,row[metric]-(before[metric] if before else 0))
        previous=current
    elapsed=time.time()-started;disk1=psutil.disk_io_counters(perdisk=True)['sdb'];q1=weighted_queue();cpu1=psutil.cpu_times()
    delta={key:getattr(disk1,key)-getattr(disk0,key) for key in ['read_count','write_count','read_bytes','write_bytes','read_time','write_time','busy_time']}
    cpu_seconds=sum(cpu1)-sum(cpu0)
    result={'utc':now(),'elapsed_seconds':elapsed,'disk':'sdb','disk_delta':delta,
       'disk_read_MiB_s':delta['read_bytes']/elapsed/1024**2,'disk_write_MiB_s':delta['write_bytes']/elapsed/1024**2,
       'disk_busy_fraction':delta['busy_time']/elapsed/1000,'disk_mean_queue_depth':(q1-q0)/elapsed/1000,
       'disk_mean_request_wait_ms':(delta['read_time']+delta['write_time'])/max(1,delta['read_count']+delta['write_count']),
       'host_iowait_fraction':(cpu1.iowait-cpu0.iowait)/cpu_seconds if cpu_seconds else None,
       'project_observed_io_by_script':dict(totals),'project_io_is_lower_bound_short_lived_processes_can_be_missed':True,
       'latest_feedback':json.loads((META/'performance/latest_feedback.json').read_text())}
    save_json(REPORT/'stage1c_io_pressure_diagnosis.json',result);print(json.dumps(result,indent=2))

if __name__=='__main__':main()
