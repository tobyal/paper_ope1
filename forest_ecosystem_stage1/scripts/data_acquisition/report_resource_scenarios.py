"""Measured pilot resource scenarios, with explicit extrapolation limits."""
import json
import numpy as np,pandas as pd
from common import *
from forest_spatial_index import OUT

def run():
    plan=json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'));lo=plan['national_center_forest_cells'];hi=plan['national_candidate_cells'];rows=[]
    st=pd.read_csv(REPORT/'structured_storage_measurements.csv')
    core=pd.read_csv(REPORT/'national_structured_storage_scenarios.csv')
    rows.append(dict(component='core Parquet partitions',low_gib=float(core.planning_lower_gib.sum()),high_gib=float(core.planning_upper_gib.sum()),scope='D2 seven variables + D3/D4 two forest groups; measured regional row costs'))
    rows.append(dict(component='structured checkpoint mirror reserve',low_gib=rows[0]['low_gib'],high_gib=rows[0]['high_gib'],scope='one additional copy reserved; SQLite metadata and historical revisions extra; not source imagery'))
    for dataset,folder,steps,groups in [('D6','forest_attributes',18,2),('D8','disturbances',242,2),('D10','sif_native',123,4),('PAIR','quality_control/paired_8day',828,2)]:
        costs=[]
        for region in plan['regions']:
            paths=list((OUT/folder).glob(f'year=*/{region["region_id"]}.parquet'));n=sum(len(pd.read_parquet(p,columns=['date'])) for p in paths);b=sum(p.stat().st_size for p in paths)
            if n:costs.append(b/n)
        rows.append(dict(component=dataset+' structured partitions',low_gib=lo*steps*groups*min(costs)/1024**3,high_gib=hi*steps*groups*max(costs)/1024**3,scope='empirical per-row regional costs; auxiliary checkpoints not included here'))
    weights=[]
    for region in plan['regions']:
        byyear={}
        for path in (OUT/'forest_grid/weights').glob('*.json'):
            obj=json.loads(path.read_text(encoding='utf-8'))
            if set(obj['grids'])!=set(region['grid_ids']):continue
            byyear[obj['year']]=byyear.get(obj['year'],0)+Path(obj['path']).stat().st_size+path.stat().st_size
        weights.extend(v/region['grid_count'] for v in byyear.values())
    rows.append(dict(component='spatial sparse weights',low_gib=lo*5*min(weights)/1024**3,high_gib=hi*5*max(weights)/1024**3,scope='five historical reference maps including D8 pre-2003; density/layout scaling uncertain'))
    raw_bytes=sum(p.stat().st_size for p in RAW.rglob('*') if p.is_file())
    rows.append(dict(component='already retained raw archive',low_gib=raw_bytes/1024**3,high_gib=raw_bytes/1024**3,scope='existing files remain; includes legacy D1, V2/V4 representative and global SIF'))
    candidates=[json.loads(l) for l in (META/'national_candidate_manifest.jsonl').read_text(encoding='utf-8').splitlines()]
    static=[]
    for ds in ['D7','D9']:
        files=json.loads((META/f'{ds}_tiles.json').read_text(encoding='utf-8'));wanted=[r for r in candidates if r['dataset']==ds]
        fields=['south','west'] if ds=='D7' else ['north','west'];keys={tuple(r[k] for k in fields) for r in wanted};chosen=[r for r in files if tuple(r[k] for k in fields) in keys and r.get('expected_bytes')]
        static.append(dict(dataset=ds,spatial_candidate_tiles=len(keys),available_catalog_files=len(chosen),catalog_file_bytes=sum(r['expected_bytes'] for r in chosen),not_confirmed_tiles=len(keys-{tuple(r[k] for k in fields) for r in chosen}),scope='catalog listing/HEAD sizes, no new pixel download; conservative candidate buffers can include nonland'))
    pd.DataFrame(rows).to_csv(REPORT/'national_storage_component_scenarios.csv',index=False);pd.DataFrame(static).to_csv(REPORT/'national_static_catalog_sizes.csv',index=False)
    cog=json.loads((REPORT/'national_cog_block_resource_scenarios.json').read_text(encoding='utf-8'));bench=pd.read_csv(REPORT/'pilot_processing_resource_benchmark.csv');cpu=[]
    for ds in ['D3','D4']:
        b=bench[bench.dataset==ds];seconds=b.qa_aggregate_median_cpu_seconds/b.grid_count
        cpu.append(dict(dataset=ds,local_qa_aggregation_cpu_hours_low=lo*828*seconds.min()/3600,local_qa_aggregation_cpu_hours_high=hi*828*seconds.max()/3600,omits='network, pairing, final exports, index creation, contention; hardware-specific scenario'))
    weight_cpu=bench.drop_duplicates('region').weight_construction_cpu_seconds/25
    index_hours=[lo*5*weight_cpu.min()/3600,hi*5*weight_cpu.max()/3600]
    provenance=[json.loads(l)['provenance'] for l in (META/'source_provenance.jsonl').read_text(encoding='utf-8').splitlines()]
    era_network=sum(p.get('network_payload_bytes',0) for p in provenance if p.get('collection')==REGISTRY['D2']['collection'])
    era_scenario=[era_network/50*lo/1024**3,era_network/50*hi/1024**3]
    monitor=json.loads((REPORT/'stage1b_resource_monitor.json').read_text(encoding='utf-8'))
    report=dict(utc=now(),storage_components=rows,static_catalog=static,cog_scenarios=cog,era5_payload_linear_scenario_gib=era_scenario,cpu_scenarios=cpu,spatial_index_cpu_hour_scenario=index_hours,measured_sampled_peak_python_rss_bytes=monitor['sampled_peak_combined_python_rss_bytes'],measured_sampled_peak_temporary_disk_bytes=monitor['sampled_peak_temporary_disk_bytes'],national_execution_started=False)
    save_json(REPORT/'national_resource_scenarios.json',report)
    text=f'''\n## 分项资源规划与可复核测量\n\n测量更新：{report['utc']}。下列情景不是统计置信区间或保证上限，也不代表已取得全国数据。\n\n'''
    text+='|组成|低情景 GiB|高情景 GiB|\n|---|---:|---:|\n'+''.join(f'|{r["component"]}|{r["low_gib"]:.3f}|{r["high_gib"]:.3f}|\n' for r in rows)
    text+='\n各项假设见 national_storage_component_scenarios.csv；不得将这些项目简单理解为新增下载量：旧原始文件已经存在，静态目录估算含已保留的少量瓦片，辅助检查点、历史版本和来源元数据仍需额外预算。当前 80 GiB 仅用于 pilot，不授权全国预算扩容。\n\n'
    for s in static:text+=f'- {s["dataset"]}：{s["spatial_candidate_tiles"]} 个空间候选，目录中 {s["available_catalog_files"]} 个文件，约 {s["catalog_file_bytes"]/1024**3:.3f} GiB；{s["not_confirmed_tiles"]} 个候选尚无对应目录文件。\n'
    text+='\n文件头实测覆盖两个获准试验瓦片、2018 年四个预定季节的 64 个源资产，仅传输文件头元数据；未启动全国影像读取。原始 IFD 给出 512×512 压缩块。CVP 历史候选格网地理包络对应 243 个去重原生块/期/资产；采用加密边界并向外取整，这仍是保守获取规划。\n\n'
    for s in cog['scenarios']:text+=f'- {s["dataset"]} 的 828 期压缩块数据响应情景：{s["forecast_compressed_payload_gib_low"]:.2f}–{s["forecast_compressed_payload_gib_high"]:.2f} GiB。\n'
    text+=f'- D2 按完整 50 格日序列响应字节线性推算：{era_scenario[0]:.2f}–{era_scenario[1]:.2f} GiB；请求分块和压缩布局改变时不能保证该比例。\n\n'
    text+='上述传输量不含发现、签名、请求头、TLS、重试和代理开销；全国其他地理区的压缩分布未核验。D3/D4 候选压缩块只读取一次并服务多个目标格，不能逐格重复读取。\n\n本地性能基准复用两地真实原始窗口，重新建立空间权重并与原权重逐列精确相等；每产品/地区重复 12 次 QA/聚合。测试时并发获取正在运行，墙钟受竞争影响，CPU 时间计时精度也有限。\n\n'
    for s in cpu:text+=f'- {s["dataset"]} 本地 QA/聚合 CPU 情景：{s["local_qa_aggregation_cpu_hours_low"]:.2f}–{s["local_qa_aggregation_cpu_hours_high"]:.2f} 小时。\n'
    text+=f'- 五参考期空间索引构建 CPU 情景：{index_hours[0]:.2f}–{index_hours[1]:.2f} 小时。\n\n'
    text+=f'''这些不是总完成时长：网络、配对、来源记录、分区输出、辅助提取和 GEE 排队未计入。本次抽样 Python 合计峰值 {monitor['sampled_peak_combined_python_rss_bytes']/1024**3:.3f} GiB，临时输出/事务峰值 {monitor['sampled_peak_temporary_disk_bytes']/1024**2:.2f} MiB；监测启动前的 D5 单 ZIP 下载还曾保存 1,587,112,818 字节的暂存文件，不能把后续流式峰值冒充全阶段精确峰值。\n\n全国试运行应继续按有界原生块处理，分离空间索引构建和时序聚合，并按 region/year 分区控制检查点与事务文件体积；保留当前实测峰值不能保证全国单进程内存。GEE 继续单请求/小分块，实际 EECU 未暴露，不预测免费额度足以承担全国任务。完成 pilot 全日历和数据质量验收后，仍需明确全国资源/源覆盖复核。本轮没有启动全国全量获取。\n'''
    text+='\n扩展前的工程验收缺口：两区均只有一个实际相交 MODIS 瓦片，跨瓦片配对共同支持和 D8 分区归并未通过独立边界案例；需先完成该验收并落实全国预算。D7 另有 9 个保守候选位置尚无目录文件，应先区分非陆地候选与真实源覆盖缺口，不伪造源文件。\n'
    (REPORT/'national_resource_plan_details.md').write_text(text,encoding='utf-8')
    path=REPORT/'revised_national_storage_estimate.md';existing=path.read_text(encoding='utf-8').split('\n## 分项资源规划与可复核测量')[0];path.write_text(existing+text,encoding='utf-8')
    (REPORT/'national_acquisition_estimate.md').write_text(existing+text,encoding='utf-8')
    print(json.dumps(dict(storage_components=len(rows),cpu_scenarios=cpu,static_catalog=static)))

if __name__=='__main__':run()
