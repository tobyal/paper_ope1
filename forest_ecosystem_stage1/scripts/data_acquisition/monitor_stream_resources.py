"""Measured sample peaks, explicitly scoped to this monitor's observation interval."""
import os,time,json
import psutil
from common import *
from forest_spatial_index import OUT

def run():
    started=now();tick=time.monotonic();peak_rss=0;peak_temp=0;samples=0;idle=0
    while True:
        processes=[]
        for p in psutil.process_iter(['pid','name','memory_info']):
            try:
                if p.pid==os.getpid() or not p.info['name'].lower().startswith('python'):continue
                cmd=' '.join(p.cmdline())
                if 'monitor_stream_resources' not in cmd and Path(p.cwd()).resolve()==ROOT.resolve():processes.append(p)
            except (psutil.AccessDenied,psutil.NoSuchProcess):pass
        rss=sum(p.info['memory_info'].rss for p in processes);temp=0
        for root in [OUT,ROOT/'data/cache',META]:
            if root.exists():
                for base,dirs,files in os.walk(root):
                    for name in files:
                        if name.endswith(('.part','.tmp','-journal','-wal')):
                            try:temp+=(Path(base)/name).stat().st_size
                            except FileNotFoundError:pass
        peak_rss=max(peak_rss,rss);peak_temp=max(peak_temp,temp);samples+=1
        if samples%20==1:save_json(REPORT/'stage1b_resource_monitor.json',dict(started_utc=started,last_sample_utc=now(),requested_sampling_pause_seconds=1,mean_elapsed_seconds_per_sample=(time.monotonic()-tick)/samples,observations=samples,sampled_peak_combined_python_rss_bytes=peak_rss,sampled_peak_temporary_disk_bytes=peak_temp,active_python_processes=len(processes),scope='All Python processes whose working directory is this project, including stdin drivers; includes SQLite journals and atomic output staging, excludes completed earlier jobs; measured sampling interval includes scan overhead, sampled peaks can miss short spikes'))
        idle=0 if processes else idle+1
        if idle>=10:break
        time.sleep(1)

if __name__=='__main__':run()
