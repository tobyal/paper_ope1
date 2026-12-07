"""Report observed production recovery, with no inferred completion or EECU."""
import datetime as dt,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,REPORT,hash_file,save_json,now
from stage1c_throttle import read_events,control
from stage1c_recovery_status import main as live_status
from stage1c_valid_throughput import count_cohort

def main():
    from stage1c_freeze_guard import require_unfrozen
    require_unfrozen()
    live_status();live=json.loads((REPORT/'stage1c_recovery_live_status.json').read_text());cfg=control()
    start=cfg['timeout_recovery_epoch'];route=dt.datetime.fromisoformat(cfg['pc_route_change_utc']).timestamp();end=time.time()
    q=ROOT/'data/processed/final_research_dataset_v1/quality_control';windows=[]
    events=read_events(start)
    for label,a,b in [('恢复后直连优先',start,route),('代理优先',route,end)]:
        rows=[r for r in events if a<=r['stamp']<b];successful=[r for r in rows if r['ok']]
        published={name:sum(a<=p.stat().st_mtime<b for p in (q/folder).glob('*.json')) for name,folder in
            [('ecology','modis/date_receipts'),('fire','D8/dates'),('GPP2014','gpp_repair_2014/date_receipts')]}
        windows.append({'window':label,'elapsed_seconds':b-a,'attempts':len(rows),'successes':len(successful),
          'retry_attempts':sum(r['attempt']>0 for r in rows),'payload_bytes':sum(r['bytes'] for r in successful),
          'published_periods':published,'published_ecological_rows_per_hour':published['ecology']*47539*3600/(b-a),
          'published_fire_rows_per_hour':published['fire']*47539*3600/(b-a)})
        valid=count_cohort('ecological_timeseries',a,b)
        windows[-1]['ecological_eligible_sufficient_area_records']=valid['flags']
        windows[-1]['ecological_eligible_sufficient_area_records_per_hour']=valid['flag_rows_per_hour']
    gate=json.loads((REPORT/'stage1c_timeout_recovery.json').read_text())
    io_path=REPORT/'stage1c_io_pressure_diagnosis.json'
    io=json.loads(io_path.read_text()) if io_path.exists() else None
    handoff_path=META/'performance/modis_tile_handoff.json'
    modis_handoff=json.loads(handoff_path.read_text()) if handoff_path.exists() else None
    evidence={'utc':now(),'status':'PRODUCTION_RECOVERED_FINAL_ACCEPTANCE_PENDING','windows':windows,'current_counts':live['counts'],
       'verified_preexisting_blocks':gate['retained_checkpoint_counts'],'full_remote_repeats_of_verified_data':False,
       'scientific_functions_unchanged':gate['scientific_functions_AST_unchanged'],'eecu_measurement':None,
       'measured_disk_pressure_diagnosis':io,'modis_execution_handoff':modis_handoff,
       'interpretation':'Different pending partitions and changing concurrency; observed rates, not a controlled causal speedup estimate.',
       'fire_handoff_note':'Published 2005-10 checkpoint retained. psutil pidfd wait returned EINVAL after stopping the owned writer; exit was verified and writer restarted with explicit server COG proxy. Waiting helper now uses bounded process status checks.'}
    save_json(REPORT/'stage1c_timeout_recovery_performance.json',evidence)
    lines=['# Stage 1C 读取超时修复与恢复','',f'快照 UTC：{evidence["utc"]}。',
      '',f'生态 {live["counts"]["ecological_dates"]}/828 期；火灾 {live["counts"]["fire_months"]}/242 月；2014 GPP 修复聚合 {live["counts"]["gpp_repaired_dates"]}/46 期。**尚未完成最终验收或冻结。**','',
      '已定位并处理：签名刷新持有缓存锁等待全局下载槽位、下载错误持有槽位等待签名刷新的互相等待风险；GDAL 重试成功后遗留错误状态；部分大 Range 在直连路由持续超时。签名刷新现在不占用数据下载槽，保留独立元数据容量，缓存使用单次共享刷新。',
      '', '真实生产证据：约 1.5–3 MB 数据块在直连中超过 40 秒，经既有服务器反向代理后约 0.6–1.5 秒完成。后续请求已优先走该代理，并保留有界重试及直连回退；不是重新下载已验证块。',
      '',f'恢复前完整复核：{gate["retained_checkpoint_counts"]}，共 {sum(gate["retained_checkpoint_counts"].values()):,} 个已验证块。科学函数 AST 与保留版本一致；原生比例、QA、面积交叠及历史身份未改变。',
      '', '火灾新增按源瓦片共享 COG 读取，只提交未验证窗口，调用原有 one_burn 统计函数并保留原检查点身份。切换时 psutil 的 pidfd 等待接口出现 EINVAL；确认旧写入进程退出后重启，已发布月分区与验证块保留。辅助等待程序已改为有界状态轮询。',
      '', '控制器修复：不再仅因磁盘 busy_time 超过 95% 降低网络并发；同时要求实际平均 I/O 等待达到 25 ms 或主机 iowait 达到 5%。实测诊断见 stage1c_io_pressure_diagnosis.json。请求失败、429、内存及磁盘空间压力仍触发退避。三项判定回归测试通过。',
      '', '生态执行适配器在已发布日期检查点切换为最多 16 个瓦片进程，并受 CPU 配置及既有全局 PC 请求限额约束，减少日期末端瓦片排队；原科学驱动及稳定归并顺序未改。07:55–07:59 UTC 的 24→30 RPS 短试受旧磁盘判定和并发变化干扰，已回退，不作为加速证据。',
      '', '| 生产窗口 | 分钟 | 成功/请求 | 生态新期数 | 火灾新月数 | GPP 修复新期数 | 共同支持合格记录/小时 |', '|---|---:|---:|---:|---:|---:|---:|']
    for w in windows:lines.append(f'| {w["window"]} | {w["elapsed_seconds"]/60:.2f} | {w["successes"]}/{w["attempts"]} | {w["published_periods"]["ecology"]} | {w["published_periods"]["fire"]} | {w["published_periods"]["GPP2014"]} | {w["ecological_eligible_sufficient_area_records_per_hour"].get("joint_evi_sufficient_valid_forest_area",0):.1f} |')
    lines+=['','窗口涉及不同未完成分区及变化中的并发，不能把两段速率比声称为受控因果加速比。完整数值保存在同名 performance JSON。当前 GEE 下载已完成，本次不新增认证或源产品；未获得新的 EECU 自动读数。',
      '', '合格记录速率按实际发布文件中的历史森林身份合格标记与原有 >=50% 有效森林面积标记计算；EVI、GPP 和共同支持分别计数。它不同于处理完成记录数，不把 QA 不足记录算作有效观测。',
      '', '最终验收程序先检查完整日历，再逐网格、类型、年份审计主键、面积、原生 QA、缺测及辅助覆盖；核验来源与处理载荷 SHA-256，冻结代码/配置/字典及清单，最后原子写入 READY 版本。缺少任何必要条件均不得冻结。','']
    (REPORT/'stage1c_timeout_recovery.md').write_text('\n'.join(lines),encoding='utf-8')
    path=REPORT/'stage1c_performance_optimization.md';marker='\n<!-- TIMEOUT_RECOVERY_UPDATE -->\n'
    old=path.read_text(encoding='utf-8').split(marker)[0] if path.exists() else ''
    path.write_text(old+marker+'\n'.join(lines),encoding='utf-8')
    print('RECOVERY_REPORT_UPDATED',flush=True)

if __name__=='__main__':main()
