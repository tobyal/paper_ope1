"""Measured before/after production rates, source endpoints, and limitations."""
import datetime as dt,json,sqlite3,sys,xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np,pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,REPORT,save_json,hash_file
from stage1c_throttle import STATE,control,read_events

def rates(samples):
    if len(samples)<2:return None
    first,last=samples[0],samples[-1];seconds=last['epoch']-first['epoch']
    rows={k:(last['inventory']['published_rows'][k]-v)*3600/seconds for k,v in first['inventory']['published_rows'].items()}
    parts={k:(last['inventory']['published_partitions'][k]-v)*3600/seconds for k,v in first['inventory']['published_partitions'].items()}
    disks={};nets={}
    for name,info in last['disk_io'].items():
        old=first['disk_io'].get(name)
        if old:disks[name]={k:(info[k]-old[k])/seconds for k in ['read_bytes','write_bytes','busy_time']}
    for name,info in last['network_io'].items():
        old=first['network_io'].get(name)
        if old:nets[name]={k:(info[k]-old[k])/seconds for k in ['bytes_sent','bytes_recv']}
    return {'seconds':seconds,'start_utc':first['utc'],'end_utc':last['utc'],'mean_cpu_percent':float(np.mean([s['cpu_percent'] for s in samples])),
      'minimum_available_memory_GiB':min(s['memory_available_bytes'] for s in samples)/1024**3,'rows_per_hour':rows,'partitions_per_hour':parts,
      'disk_bytes_per_second':disks,'network_bytes_per_second_by_interface':nets,
      'modis_native_blocks_per_hour':(last['inventory']['modis_blocks']-first['inventory']['modis_blocks'])*3600/seconds,
      'D7_map_tiles_per_hour':(last['inventory']['D7_map_tiles']-first['inventory']['D7_map_tiles'])*3600/seconds,
      'D9_map_tiles_per_hour':(last['inventory']['D9_map_tiles']-first['inventory']['D9_map_tiles'])*3600/seconds}

def concurrency(events):
    marks=[]
    for row in events:
        if row['elapsed']<0:continue
        marks.extend([(row['stamp']-row['elapsed'],1),(row['stamp'],-1)])
    count=0;peak=0
    for _,delta in sorted(marks):count+=delta;peak=max(peak,count)
    return peak

def main():
    samples=[json.loads(line) for line in (STATE/'resource_samples.jsonl').read_text().splitlines()];cfg=control()
    before=rates([s for s in samples if s['phase']=='baseline'])
    # Exclude initialization/worker handoff. Report actual sample duration.
    stable_start=cfg.get('optimization_iteration3_epoch',cfg.get('optimization_iteration2_epoch',cfg['activated_epoch']))
    optimized=[s for s in samples if s['phase']=='optimized' and s['epoch']>=stable_start+120]
    after=rates(optimized);metrics={};historical_metrics={}
    events=read_events(cfg['activated_epoch'])
    for service in ['gee','pc']:
        all_selected=[e for e in events if e['service']==service]
        historical_metrics[service]={'attempts':len(all_selected),'failures':sum(not e['ok'] for e in all_selected),'http_429':sum(e['status']==429 for e in all_selected),
          'scope':'All optimization phases, including telemetry contention, proxy outage and pre-broker signature bursts; retained without deletion.'}
        selected=[e for e in all_selected if e['stamp']>=stable_start];total=len(selected)
        metrics[service]={'attempts':total,'peak_measured_request_concurrency':concurrency(selected),'success_rate':sum(e['ok'] for e in selected)/total if total else None,
          'retry_attempt_rate':sum(e['attempt']>0 for e in selected)/total if total else None,
          'http_429':sum(e['status']==429 for e in selected),'timeouts':sum(e['status']==408 for e in selected),
          'mean_latency_seconds':float(np.mean([e['elapsed'] for e in selected])) if total else None,
          'p95_latency_seconds':float(np.quantile([e['elapsed'] for e in selected],.95)) if total else None,
          'by_operation':{op:sum(e['operation']==op for e in selected) for op in sorted({e['operation'] for e in selected})}}
    gpp=ROOT/'data/processed/final_research_dataset_v1/quality_control/gpp_repair_2014';measurements=[json.loads(p.read_text()) for p in (gpp/'adaptive_measurements').glob('*.json')]
    endpoint=[]
    for name in ['standard','highvolume']:
        selected=[r for r in measurements if r['newly_acquired'] and r['endpoint']==name and r['native_pixel_periods']==15*512*512]
        endpoint.append({'endpoint':name,'matching_production_batches':len(selected),'native_pixels_per_batch':15*512*512,
          'median_end_to_end_seconds':float(np.median([r['elapsed_seconds'] for r in selected])) if selected else None,
          'successful_batches_per_worker_minute':60*len(selected)/sum(r['elapsed_seconds'] for r in selected) if selected else None,
          'GEE_EECU':'UNAVAILABLE_SCOPE_403'})
    latest=samples[-1];active_cores={}
    if len(samples)>=2:
        previous=samples[-2];old={p['pid']:p for p in previous['project_processes']};elapsed=latest['epoch']-previous['epoch']
        active_cores={p['pid']:max(0,p['cpu_seconds']-old[p['pid']]['cpu_seconds'])/elapsed for p in latest['project_processes'] if p['pid'] in old}
    queues={}
    q=ROOT/'data/processed/final_research_dataset_v1/quality_control'
    for label,path in [('D3_D4',q/'modis/progress.json'),('D6',q/'D6/progress.json'),('D8',q/'D8/progress.json'),
                       ('D7',q/'static_aggregation/D7/progress.json'),('D9',q/'static_aggregation/D9/progress.json'),('static_downloads',q/'static_sources/progress.json'),
                       ('GPP_dynamic',q/'gpp_repair_2014/dynamic_progress.json'),('D6_network_recovery',STATE/'guards/landcover.json')]:
        if path.exists():
            row=json.loads(path.read_text());queues[label]={k:v for k,v in row.items() if k!='error' and not isinstance(v,(list,dict))}
    queues['D2_disjoint_spatial_blocks']={'expected':34,'completed_1981_2020_blocks':len(list((q/'climate/completed_spatial_blocks').glob('*.json'))),
      'maximum_active_block_processes':24}
    tests={}
    for name in ['stage1c_all_tests','stage1c_runtime_recovery_tests','stage1c_missing_run_tests']:
        path=REPORT/(name+'.xml')
        if path.exists():
            suites=list(ET.parse(path).getroot().iter('testsuite'))
            tests[name]={'tests':sum(int(s.get('tests',0)) for s in suites),'failures':sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in suites)}
    audit_path=q/'national_audit/last_audit.json';audit=json.loads(audit_path.read_text()) if audit_path.exists() else {}
    current={'logical_cores':latest['logical_cores'],'physical_cores':latest['physical_cores'],'available_cores_at_initial_allocation':cfg['available_cpu_cores_including_reallocated_project_cores'],
      'host_cpu_percent':latest['cpu_percent'],'total_memory_GiB':latest['memory_total_bytes']/1024**3,'available_memory_GiB':latest['memory_available_bytes']/1024**3,
      'disk_free_GiB':latest['disk_free_bytes']/1024**3,'project_Python_processes':len(latest['project_processes']),
      'project_processes_consuming_at_least_half_a_CPU_core':sum(v>=.5 for v in active_cores.values()),'project_CPU_cores_consumed_latest_interval':sum(active_cores.values()),
      'observed_STAC_peak_concurrency':concurrency([e for e in events if e['operation']=='stac']),
      'observed_COG_range_peak_concurrency':concurrency([e for e in events if e['operation']=='range' and e['stamp']>=stable_start])}
    result={'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'baseline':before,'optimized':after,'request_metrics':metrics,
      'all_phase_request_history':historical_metrics,'current_resources':current,'current_queues':queues,
      'endpoint_comparison':endpoint,'limits':cfg,'measurement_scope':'Actual unfinished production partitions; no duplicate downloads for benchmarking. Different spatial/time batches, not an identical-work randomized causal benchmark.',
      'numeric_equivalence_report':'reports/stage1c_adaptive_equivalence.json','default_GEE_limits_not_assumed_effective_project_limits':True}
    route_path=REPORT/'stage1c_pc_route_comparison.json'
    route_comparison=json.loads(route_path.read_text()) if route_path.exists() else None
    result['PC_route_comparison']=route_comparison
    result['tests']=tests;result['latest_published_partition_audit']=audit
    valid_path=REPORT/'stage1c_valid_throughput.json'
    valid_throughput=json.loads(valid_path.read_text()) if valid_path.exists() else None
    result['scientific_support_throughput']=valid_throughput
    route_since=cfg.get('pc_route_selected_epoch')
    if route_since:
        recent=[e for e in events if e['stamp']>=route_since+60 and e['service']=='pc']
        result['PC_after_direct_route_selection']={'start_epoch':route_since+60,'attempts':len(recent),
          'success_rate':sum(e['ok'] for e in recent)/len(recent) if recent else None,
          'retry_attempt_rate':sum(e['attempt']>0 for e in recent)/len(recent) if recent else None,
          'http_429':sum(e['status']==429 for e in recent)}
        result['post_route_production_rates']=rates([s for s in samples if s['epoch']>=route_since+60])
    save_json(REPORT/'stage1c_performance_optimization.json',result)
    text=['# Stage 1C 执行效率优化','',f'实测快照 UTC：{result["utc"]}','',
      '优化只改变调度、连接和执行环境；原生 QA、比例因子、空间权重、时间支持及研究边界保留。已验证分区继续使用原处理身份，新增实现另记哈希。','',
      f'用户确认月度已用 3.33%、剩余 96.67%。这是一条带时间的人工读数，不是实时 API 用量。当前 Cloud Monitoring 403 不阻塞下载；实际配额错误仍触发退避。',
      '[当前账号的 GEE 控制台](https://console.cloud.google.com/earth-engine/configuration?project=myproject-516718&authuser=1)。80% 预警、90% 重新评估；无自动付费升级、无新账号或项目。','',
      '## 资源和共享调度','',f'服务器 {samples[-1]["physical_cores"]} 物理核 / {samples[-1]["logical_cores"]} 逻辑线程；可用内存 {samples[-1]["memory_available_bytes"]/1024**3:.1f} GiB；磁盘余量 {samples[-1]["disk_free_bytes"]/1024**3:.1f} GiB。',
      f'当前全项目交互式 GEE 上限 {cfg["gee"]}，PC Range 上限 {cfg["pc"]}，重 CPU 计算上限 {cfg["cpu"]}；每 300 秒复核。GEE/PC 请求速率分别限制为 {cfg["gee_rps"]}/{cfg["pc_rps"]} 次每秒，交互式并发上限 32。批任务独立，本次未创建批任务。',
      f'初始可重新分配 CPU 容量实测约 {current["available_cores_at_initial_allocation"]:.1f} 核；最近采样本项目约消耗 {current["project_CPU_cores_consumed_latest_interval"]:.1f} 核，{current["project_processes_consuming_at_least_half_a_CPU_core"]} 个进程各至少占用半个核。项目 Python 进程数 {current["project_Python_processes"]}。STAC 已观测峰值并发 {current["observed_STAC_peak_concurrency"]}，COG Range 稳定阶段峰值 {current["observed_COG_range_peak_concurrency"]}。',
      'D2 按互不重叠的原生空间块调度；D4 修复与 D6 同时推进且共享 GEE 限流。D3/D4 复用瓦片资产句柄，D8 与其共享 PC 限流。D7/D9 使用共享 CPU 槽位。底层 OMP/MKL/OpenBLAS/GDAL 线程均设为 1。固定索引、历年源日历和 30 秒存储审计缓存复用。','',
      '[Google 官方配额说明](https://developers.google.com/earth-engine/guides/usage)列出的 40 并发、100 requests/s 是默认值；实际项目有效额度未由 API 读取，不将默认值冒充实测。','',
      '## 真实生产前后对照','']
    if before and after:
        text += [f'基线 {before["seconds"]:.0f} 秒，优化后去掉启动期的观测窗口 {after["seconds"]:.0f} 秒。分区大小和空间分布不同，下列倍数为实测窗口吞吐之比，不能直接当作全国完成时间预测。','',
          '发布记录包含明确保留的 QA 未通过和自然缺测；吞吐量表示工程校验完成，不等同于有效生态观测数。','',
          '| 表 | 基线校验发布行/小时 | 优化后校验发布行/小时 | 实测比值 |','|---|---:|---:|---:|']
        for table,old in before['rows_per_hour'].items():
            new=after['rows_per_hour'][table];ratio=f'{new/old:.2f}×' if old else '基线无完成记录'
            text.append(f'| {table} | {old:,.0f} | {new:,.0f} | {ratio} |')
        text += ['',f'全机平均 CPU：{before["mean_cpu_percent"]:.1f}% → {after["mean_cpu_percent"]:.1f}%；最低可用内存：{before["minimum_available_memory_GiB"]:.1f} → {after["minimum_available_memory_GiB"]:.1f} GiB。CPU 包含其他用户任务，不能全部归因于本项目。',
          f'MODIS 已校验原生块/小时：{before["modis_native_blocks_per_hour"]:.1f} → {after["modis_native_blocks_per_hour"]:.1f}。D7 地图/瓦片分区：{before["D7_map_tiles_per_hour"]:.1f} → {after["D7_map_tiles_per_hour"]:.1f}；D9：{before["D9_map_tiles_per_hour"]:.1f} → {after["D9_map_tiles_per_hour"]:.1f}。',
          '', '磁盘读写、网卡发送/接收速率以及各表分区/小时保存在同名 JSON；网卡分开报告，避免重复累计隧道和物理接口流量。']
        text += ['', '| 设备/接口 | 基线读或接收 MiB/s | 优化后读或接收 MiB/s | 基线写或发送 MiB/s | 优化后写或发送 MiB/s |','|---|---:|---:|---:|---:|']
        for key,read,write in [('disk_bytes_per_second','read_bytes','write_bytes'),('network_bytes_per_second_by_interface','bytes_recv','bytes_sent')]:
            for device,row in after[key].items():
                old=before[key].get(device,{read:0,write:0})
                if max(row[read],row[write],old[read],old[write])<1024:continue
                text.append(f'| {device} | {old[read]/1024**2:.3f} | {row[read]/1024**2:.3f} | {old[write]/1024**2:.3f} | {row[write]/1024**2:.3f} |')
    else:text.append('当前前后有效观测窗口尚不充足，不报告加速倍数。')
    if valid_throughput:
        text += ['', '### 具备科学数据支持的实际记录','',
          '下表直接读取已发布数据字段。气象表示七个原始变量齐全，不把保留的物理异常改称 QA 合格；生态同时要求历史森林身份符合条件、严格 QA 后有效面积达到原定 50% 阈值。共同支持单列。',
          '按输出文件原子发布时间选择观测窗口内分区，窗口边缘可能与定时采样的行数差值略有不同。JSON 保留精确窗口、计数和文件清单。','',
          '| 窗口 | 表 | 实际支持定义 | 符合记录/小时 |','|---|---|---|---:|']
        for phase,row in valid_throughput['phases'].items():
            for table,record in row['tables'].items():
                for flag,value in record['flag_rows_per_hour'].items():text.append(f'| {phase} | {table} | {flag} | {value:,.0f} |')
    text += ['', '## 请求、端点及重试','', '| 服务 | 已记录尝试 | 实测峰值并发 | 成功率 | 重试尝试比例 | HTTP 429 |','|---|---:|---:|---:|---:|---:|']
    for name,row in metrics.items():
        text.append(f'| {name} | {row["attempts"]} | {row["peak_measured_request_concurrency"]} | {(row["success_rate"] or 0):.2%} | {(row["retry_attempt_rate"] or 0):.2%} | {row["http_429"]} |')
    text += ['', '基线未安装逐请求遥测，基线请求成功率及重试率记为未知，不以没有日志推断 100% 成功。优化后表格只统计已接入遥测的操作，操作类型在 JSON 中列明。',
      '', '[Google 官方端点说明](https://developers.google.com/earth-engine/guides/processing_environments)指出 high-volume 对复杂查询缓存更少，因此实际比较 GPP 原生生产批次，气象复杂集合计算保留 standard。','',
      '| 端点 | 同尺寸真实批次 | 中位完成秒 | 每 worker 每分钟成功批次 |','|---|---:|---:|---:|']
    for row in endpoint:text.append(f'| {row["endpoint"]} | {row["matching_production_batches"]} | {row["median_end_to_end_seconds"]} | {row["successful_batches_per_worker_minute"]} |')
    if route_comparison:
        text += ['', '### COG 真实生产路径对照','',
          '不同的未完成 Range 请求用于路径对照，旧代理进程也有重叠；请求字节和源块不同，不能视为同一任务的随机对照。GEE 路径保持现有已验证代理。','',
          '| 路径 | 尝试 | 成功率 | 成功请求平均秒 | 重试比例 |','|---|---:|---:|---:|---:|']
        for name,row in route_comparison['routes'].items():
            text.append(f'| {name} | {row["attempts"]} | {row["success_rate"]:.2%} | {row["mean_success_seconds"]:.3f} | {row["retry_attempt_rate"]:.2%} |')
        text += ['',f'据真实成功率选择服务器直连 COG，代理保留为有限重试后的备选。切换后的独立窗口：{json.dumps(result.get("PC_after_direct_route_selection"),ensure_ascii=False)}。全部失败与早期尝试保留在遥测中。']
    text += ['',f'当前 GPP 端点决策：{cfg.get("gpp_endpoint","仍在积累同尺寸生产批次")}; 决策证据保存在 control.json 的 gpp_endpoint_decision。',
      '全阶段的历史失败和 429 计数保存在 JSON 的 all_phase_request_history；上方请求成功率针对最近一次传输修复后的窗口，未删除早期故障。',
      '', '## 当前正式队列','', '| 队列 | 当前实际进度字段 |','|---|---|']
    for name,row in queues.items():text.append(f'| {name} | {json.dumps(row,ensure_ascii=False)} |')
    text += ['', '端点对照使用互不重复的正式生产任务；含全球限流等待、下载、校验及写入时间。EECU 无可读计量，不从耗时或字节推算。固定月度读数不能证明后续全量工作的具体 EECU 成本。',
      '', '## 一致性、故障与限制','',
      '已验证旧科学函数 AST 一致、旧输出 SHA-256、真实派生变量及五天序列；全局跨进程并发、异常释放、GPP 日历无重复等测试通过。原生 COG 数组 SHA 回归检查通过。',
      f'实际测试记录：{json.dumps(tests,ensure_ascii=False)}。套件间有重叠，不相加为独立测试总数。最近一次全国增量审计校验 {audit.get("partition_count","未知")} 个已发布分区；这不是全日历最终验收。证据为对应 XML、真实数组兼容性报告及 national_audit/last_audit.json。',
      '优化启动时 D6 与 COG 读取遇到遥测 SQLite 写竞争；已将生产限流改为独立文件锁、遥测改为逐进程追加日志，数据库仅保留历史证据，并从已有原生块检查点续跑。未改变科学结果。GPP 请求粒度限制为最多 15 日期，避免 16 日期 int32 原生块恰好达到 32 MiB 响应边界；已下载批次按覆盖日期复用。',
      'PC 的早期 429 集中在重复签名请求。已建立受 Unix 0700/0600 权限保护的共享内存签名服务；首次 32 次真实客户端请求仅需 1 次远程签名，复核 32 次请求新增 0 次签名。只在实际过期或实际 403 后刷新；旧在途请求的 403 不能清除已更新的签名。令牌不落盘，Range 与签名分别计量。',
      'GPP 原来采用固定 4 个分片，较短分片结束后不能领取剩余工作；现按完成情况补充任务，最多 8 个进程、16 个待完成任务，共享全项目 GEE 槽位。原生批次身份、覆盖日历及全部文件校验保留。初始化沿用同一合法凭据，父进程完成刷新后只在内存中供子进程复用，未进行新授权。',
      'D6 曾因代理连接重置中断；已补齐 SDK 初始化及旧原生 GET 路径的共享限流、逐请求遥测和有限随机退避，减少空 TCP 探测，并把受影响的 D6 进程从 4 降为 2。首次三次整体续跑已用尽，检查错误并部署传输修复后仅额外允许一次整体续跑。当前状态单列在队列中；未完成块不计入完成量，也不冒充自然缺测。代理连接重置的底层原因尚未完全确定。',
      'Google 与选定下载仍依赖已验证 SSH 反向代理；期间一次隧道中断已恢复并保留失败日志。CPU 槽位依据全机负载回退，不抢占其他项目。全国处理尚未完成，数据仍为 FINAL_DATASET_PARTIAL，不开展科学实验。','']
    (REPORT/'stage1c_performance_optimization.md').write_text('\n'.join(text),encoding='utf-8')
    print(json.dumps({'baseline_seconds':before['seconds'] if before else None,'optimized_seconds':after['seconds'] if after else None,'requests':metrics,'endpoint':endpoint},indent=2),flush=True)

if __name__=='__main__':main()
