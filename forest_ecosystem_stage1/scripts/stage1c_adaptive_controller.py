"""Five-minute production feedback with bounded growth and pressure backoff."""
import datetime as dt,fcntl,json,math,os,sqlite3,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import psutil
from common import ROOT,META,save_json,process_lock
from stage1c_throttle import STATE,control,read_events

def disk_latency_pressure(samples, device='sdb'):
    """Busy time alone is not saturation: require observed delay as well."""
    result={'busy_fraction':None,'mean_request_wait_ms':None,'host_iowait_fraction':None,'pressure':False}
    if len(samples)<2:return result
    first,last=samples[0],samples[-1];elapsed=last['epoch']-first['epoch']
    if elapsed<=0 or device not in first['disk_io'] or device not in last['disk_io']:return result
    a,b=first['disk_io'][device],last['disk_io'][device]
    result['busy_fraction']=(b['busy_time']-a['busy_time'])/(elapsed*1000)
    requests=sum(b[k]-a[k] for k in ['read_count','write_count'])
    if requests>0:result['mean_request_wait_ms']=sum(b[k]-a[k] for k in ['read_time','write_time'])/requests
    ta,tb=first.get('cpu_times',{}),last.get('cpu_times',{})
    # guest/guest_nice are already included in user/nice on Linux.
    total=sum(tb[k]-ta.get(k,0) for k in tb if k not in ['guest','guest_nice'])
    if total>0:result['host_iowait_fraction']=(tb.get('iowait',0)-ta.get('iowait',0))/total
    result['pressure']=result['busy_fraction']>.95 and ((result['mean_request_wait_ms'] or 0)>=25 or (result['host_iowait_fraction'] or 0)>=.05)
    return result

def inspect_window(seconds=300):
    cfg=control();now=time.time();result={}
    events=read_events(now-seconds)
    for service in ['gee','pc']:
            rows=[r for r in events if r['service']==service];total=len(rows);ok=sum(r['ok'] for r in rows);retries=sum(r['attempt']>0 for r in rows)
            limited=sum(r['status']==429 for r in rows);nbytes=sum(r['bytes'] for r in rows);latency=sum(r['elapsed'] for r in rows)/total if total else None
            result[service]={'attempts':total,'successes':ok or 0,'success_rate':(ok or 0)/total if total else None,
              'retry_attempt_rate':(retries or 0)/total if total else None,'http_429':limited or 0,'payload_bytes':nbytes or 0,'mean_request_seconds':latency}
    sample=json.loads((STATE/'latest_resource_sample.json').read_text());memory_pressure=sample['memory_available_bytes']<32*1024**3
    disk_pressure=sample['disk_free_bytes']<45*1024**3
    # Linux disk busy_time is an occupancy indicator, not a queue-depth claim.
    samples=[json.loads(line) for line in (STATE/'resource_samples.jsonl').read_text().splitlines()[-25:]]
    disk_observation=disk_latency_pressure(samples);disk_busy=disk_observation['busy_fraction']
    changes={}
    with (STATE/'.control.lock').open('a+b') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);cfg=control()
        for service in ['gee','pc']:
            s=result[service];bad=s['http_429']>0 or (s['attempts']>=20 and (s['success_rate']<.98 or s['retry_attempt_rate']>.05))
            pressure=memory_pressure or disk_pressure or disk_observation['pressure']
            old=cfg[service]
            if bad or pressure:cfg[service]=max(2,int(old*.75))
            elif s['attempts']>=20 and now-cfg.get('last_reduction_epoch',0)>=seconds:
                cfg[service]=min(cfg[service+'_max'],math.ceil(old*1.25))
            if old!=cfg[service]:changes[service]={'from':old,'to':cfg[service],'reason':'backoff' if bad or pressure else 'stable measured production'}
        old=cfg['cpu']
        if memory_pressure or disk_pressure or disk_observation['pressure']:cfg['cpu']=max(4,int(old*.75))
        elif sample['cpu_percent']<88:cfg['cpu']=min(cfg['cpu_max'],math.ceil(old*1.25))
        elif sample['cpu_percent']>97:cfg['cpu']=max(4,int(old*.8))
        if old!=cfg['cpu']:changes['cpu']={'from':old,'to':cfg['cpu'],'reason':'measured host resource pressure'}
        cfg['last_feedback_epoch']=now;cfg['google_console_authuser']=1
        cfg['console_link']='[GEE 控制台](https://console.cloud.google.com/earth-engine/configuration?project=myproject-516718&authuser=1)'
        usage=cfg.get('monthly_usage_percent')
        if usage is not None and usage>=90:cfg['quota_warning']='REASSESS_GEE_SCHEDULE'
        elif usage is not None and usage>=80:cfg['quota_warning']='MONTHLY_USAGE_WARNING'
        cfg['quota_automatic_monitoring']='UNAVAILABLE_SCOPE_403; user reading is timestamped, not live usage'
        if not cfg.get('gpp_endpoint'):
            import statistics
            folder=ROOT/'data/processed/final_research_dataset_v1/quality_control/gpp_repair_2014/adaptive_measurements'
            measured=[json.loads(p.read_text()) for p in folder.glob('*.json')]
            times={endpoint:[r['elapsed_seconds'] for r in measured if r['newly_acquired'] and r['endpoint']==endpoint and r['native_pixel_periods']==15*512*512]
                   for endpoint in ['standard','highvolume']}
            if all(len(values)>=10 for values in times.values()):
                medians={name:statistics.median(values) for name,values in times.items()};best=min(medians,key=medians.get)
                cfg['gpp_endpoint']=best;cfg['gpp_endpoint_decision']={'median_seconds':medians,'batch_counts':{k:len(v) for k,v in times.items()},
                  'scope':'Different real unfinished 15-date 512x512 batches, includes limiter wait and publication; EECU unavailable','decided_epoch':now}
        save_json(STATE/'control.json',cfg)
    return {'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'window_seconds':seconds,'requests':result,'changes':changes,
      'host_cpu_percent':sample['cpu_percent'],'disk_busy_fraction':disk_busy,'disk_latency_observation':disk_observation,'memory_pressure':memory_pressure,'disk_free_pressure':disk_pressure,
      'EECU_measured':'UNAVAILABLE_SCOPE_403','effective_limits':{k:cfg[k] for k in ['gee','pc','cpu','gee_rps','pc_rps']}}

def main():
    with process_lock(STATE/'.controller.lock',timeout=1):
        while True:
            time.sleep(300);result=inspect_window()
            with (STATE/'adaptive_feedback.jsonl').open('a') as out:out.write(json.dumps(result)+'\n')
            save_json(STATE/'latest_feedback.json',result);print('ADAPTIVE_FEEDBACK',result,flush=True)

if __name__=='__main__':main()
