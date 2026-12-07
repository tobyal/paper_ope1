"""Evidence-based interim national inventory. Never freezes an unfinished dataset."""
import datetime as dt,json,os,sys,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import pandas as pd,pyarrow.parquet as pq,yaml,numpy as np
from common import ROOT,META,REPORT,hash_file,save_json,REGISTRY
from stage1c_native_support import BASE

FROZEN=META/'final_dataset_v1'
TABLES=['forest_grid_attributes','climate_daily','hydrology_pentad','ecological_timeseries','forest_annual_attributes','disturbance_history','sif_validation']

def load(path,default=None):return json.loads(path.read_text()) if path.exists() else default
def records(folder,pattern='*.json'):return [load(p) for p in sorted(folder.glob(pattern))]
def size(folder):return sum(p.stat().st_size for p in folder.rglob('*') if p.is_file()) if folder.exists() else 0

def main():
    from stage1c_freeze_guard import require_unfrozen
    require_unfrozen()
    stamp=dt.datetime.now(dt.timezone.utc).isoformat();FROZEN.mkdir(parents=True,exist_ok=True)
    grid=pd.read_parquet(FROZEN/'spatial_grid_registry.parquet');groups=pd.read_parquet(FROZEN/'forest_group_registry.parquet')
    n=len(grid);g=len(groups);q=BASE/'quality_control';inventory=[];columns={}
    for table in TABLES:
        for path in sorted((BASE/table).rglob('*.parquet')):
            meta=pq.read_metadata(path);inventory.append({'table':table,'path':str(path.relative_to(ROOT)),'bytes':path.stat().st_size,'rows':meta.num_rows})
            if table not in columns:columns[table]=str(pq.read_schema(path))
    pd.DataFrame(inventory).to_csv(FROZEN/'published_partition_inventory.csv',index=False)
    counts={t:sum(r['rows'] for r in inventory if r['table']==t) for t in TABLES}
    climate=[r for r in records(q/'climate') if r and 'rows' in r and 'date_start' in r]
    eco=records(q/'modis/date_receipts');fire=records(q/'D8/dates');lc=records(q/'D6/dates')
    # Use the same inventory cohort for row counts and period counts; other
    # workers may publish another receipt while this read-only report runs.
    eco_dates={Path(r['path']).stem for r in inventory if r['table']=='ecological_timeseries'}
    fire_dates={Path(r['path']).stem for r in inventory if r['table']=='disturbance_history' and '/kind=fire/' in r['path']}
    lc_years={Path(r['path']).parent.name.removeprefix('year=') for r in inventory if r['table']=='forest_annual_attributes' and r['path'].endswith('/landcover.parquet')}
    eco=[r for r in eco if r.get('date') in eco_dates]
    fire=[r for r in fire if r.get('date') in fire_dates]
    lc=[r for r in lc if str(r.get('date',''))[:4] in lc_years]
    sif=load(FROZEN/'D10_processing_semantics.json',{});decision=load(FROZEN/'D5_final_decision.json',{})
    temporal=[]
    for year in range(1981,2021):
        days=(dt.date(year+1,1,1)-dt.date(year,1,1)).days
        for table,expected in [('climate_daily',n*days),('hydrology_pentad',n*73)]:
            actual=sum(r['rows'] for r in inventory if r['table']==table and f'year={year}/' in r['path'])
            temporal.append({'table':table,'year':year,'expected_rows':expected,'published_rows':actual,'unprocessed_rows':max(0,expected-actual),'processing_calendar_complete':actual==expected,'missing_observations_inferred_from_unprocessed':False})
    for year in range(2003,2021):
        for table,expected in [('ecological_timeseries',g*46),('forest_annual_attributes',g)]:
            actual=sum(r['rows'] for r in inventory if r['table']==table and f'year={year}/' in r['path'] and (table!='forest_annual_attributes' or r['path'].endswith('/landcover.parquet')))
            temporal.append({'table':table,'year':year,'expected_rows':expected,'published_rows':actual,'unprocessed_rows':max(0,expected-actual),'processing_calendar_complete':actual==expected,'missing_observations_inferred_from_unprocessed':False})
    for year in range(2000,2021):
        actual=sum(r['rows'] for r in inventory if 'kind=fire/' in r['path'] and f'year={year}/' in r['path']);expected=g*(2 if year==2000 else 12)
        temporal.append({'table':'disturbance_history/fire','year':year,'expected_rows':expected,'published_rows':actual,'unprocessed_rows':max(0,expected-actual),'processing_calendar_complete':actual==expected,'missing_observations_inferred_from_unprocessed':False})
    for year in range(2001,2021):
        actual=sum(r['rows'] for r in inventory if 'kind=forest_loss/' in r['path'] and f'year={year}/' in r['path'])
        temporal.append({'table':'disturbance_history/forest_loss','year':year,'expected_rows':g,'published_rows':actual,'unprocessed_rows':max(0,g-actual),'processing_calendar_complete':actual==g,'missing_observations_inferred_from_unprocessed':False})
    for year,periods in [(2018,31),(2019,46),(2020,46)]:
        actual=sum(r['rows'] for r in inventory if r['table']=='sif_validation' and f'year={year}/' in r['path']);expected=n*periods
        temporal.append({'table':'sif_validation','year':year,'expected_rows':expected,'published_rows':actual,'unprocessed_rows':max(0,expected-actual),'processing_calendar_complete':actual==expected,'missing_observations_inferred_from_unprocessed':False})
    pd.DataFrame(temporal).to_csv(FROZEN/'temporal_coverage.csv',index=False)
    registry={k:v.copy() for k,v in REGISTRY.items() if k in [f'D{i}' for i in range(1,11)]}
    registry['D5']={'product':'CAFA V4.0','figshare_record_version':5,'status':'NOT_ADOPTED','reason':'Official V4 license/usage conditions remain unspecified; V2 license not substituted.','source':'https://api.figshare.com/v2/articles/24464170/versions/5'}
    repaired_count=sum(str(r.get('date','')).startswith('2014-') for r in eco)
    registry['D4']['distribution_investigation']=f'PC/GEE native 2014 distribution differences verified; same HDF production batch not established; uniform same-product repair has published {repaired_count}/46 national periods.'
    (FROZEN/'dataset_registry.yaml').write_text(yaml.safe_dump({'freeze_state':'DRAFT_IN_PROGRESS','products':registry},allow_unicode=True,sort_keys=False),encoding='utf-8')
    # Fixed geographic reporting boxes cover all acquisition grids. They are not
    # climate-zone polygons and never change the forest acquisition domain.
    lon=grid.longitude;lat=grid.latitude
    zone=np.select([(lat>=40)&(lon>=115),(lat>=35)&(lon<105),(lat>=35),(lon<105),(lat<25),(lon>=115)],
       ['NORTHEAST_BOX','NORTHWEST_BOX','NORTH_CENTRAL_BOX','SOUTHWEST_BOX','SOUTH_BOX','EAST_BOX'],default='CENTRAL_BOX')
    spatial=grid[['grid_id','longitude','latitude']].copy();spatial['reporting_region']=zone
    spatial['reporting_spatial_block']=(np.floor(lat).astype(int).astype(str)+'N_'+np.floor(lon).astype(int).astype(str)+'E')
    spatial.to_parquet(FROZEN/'geographic_reporting_regions.parquet',index=False)
    joined=groups.merge(spatial,on='grid_id',validate='many_to_one')
    coverage=joined.groupby(['reporting_region','forest_type']).grid_id.nunique().rename('independent_acquisition_grids').reset_index()
    coverage['below_100_grid_coverage_warning']=coverage.independent_acquisition_grids<100;coverage['annual_scientific_eligibility_required']=True
    coverage.to_csv(FROZEN/'spatial_coverage.csv',index=False)
    joined.groupby(['reporting_spatial_block','forest_type']).grid_id.nunique().rename('independent_acquisition_grids').reset_index().to_parquet(FROZEN/'spatial_block_coverage.parquet',index=False)
    status={'generated_utc':stamp,'status':'FINAL_DATASET_PARTIAL','frozen':False,'scientific_experiments_allowed':False,
      'selected_acquisition_grids':n,'forest_groups_historical_union':g,'published_rows':counts,
      'ecological_dates_published':len(eco),'fire_months_published':len(fire),'landcover_years_published':len(lc),
      'D5':'NOT_ADOPTED','D10_calendar_complete':sif.get('processing_calendar_complete',False),
      'final_acceptance_audit_complete':False,'reason':'National processing and complete per-grid quality audit are still running; no automatic READY promotion.'}
    save_json(FROZEN/'dataset_version.json',status);save_json(REPORT/'stage1c_live_status.json',status)
    sources={'D1':'CVP seven official map files and retained metadata','D2':'Per-chunk native GEE downloads and historical Stage1B processing IDs',
      'D3/D4':'PC STAC item/production batch, native window/raw array SHA, source pixel QA, weights and block receipt',
      'D6/D8':'Product-specific native affine/weights and source receipts','D7/D9':'Official source files/sidecar SHA and disjoint native area aggregates',
      'D10':'Three preserved NetCDF files and source-scale/window receipts'}
    with (FROZEN/'source_provenance.jsonl').open('w',encoding='utf-8') as out:
        for key,value in sources.items():out.write(json.dumps({'dataset':key,'status':'INDEX_OF_IMMUTABLE_SOURCE_EVIDENCE','evidence':value,'root':'data/processed/final_research_dataset_v1/quality_control','snapshot_utc':stamp})+'\n')
    with (FROZEN/'processing_manifest.jsonl').open('w',encoding='utf-8') as out:
        for folder in ['climate','modis/date_receipts','D6/dates','D8/dates','sif','static_aggregation/D7/final_receipts','static_aggregation/D9/final_receipts']:
            for path in sorted((q/folder).glob('*.json')):
                row=load(path)
                if row and ('sha256' in row or 'identity' in row):out.write(json.dumps({'receipt_path':str(path.relative_to(ROOT)),'receipt_sha256':hash_file(path),'record':row},ensure_ascii=False)+'\n')
    save_json(FROZEN/'dataset_checksums.json',{'status':'NOT_FINAL_INVENTORY_STILL_GROWING','receipt_integrity_index':'processing_manifest.jsonl','published_partition_inventory_sha256':hash_file(FROZEN/'published_partition_inventory.csv'),'final_full_file_rehash_pending':True})
    limitations=[
       '全国数据仍在建设，尚未完成的分区不能解释为自然缺测；禁止据此启动科学实验。',
       'CVP 为五年一期、1 km 森林身份；严格使用早于观测年的地图。历史并集仅定义获取范围，不代表每一年均符合科学样本要求。1990 年无更早地图。',
       'CVP Krasovsky 基准未明确，采用 PROJ 名义坐标变换；不声称亚公里森林身份精度。NoData 保留为未知。',
       '2014 年 GPP 两个同版本分发渠道的原生数值/QA 存在差异；原始 NASA HDF 需要 Earthdata 授权，生产批次一致性尚未核实，不能直接归因于转换缺陷。',
       'D5 V4 许可不明确，正式决定 NOT_ADOPTED；不混用 V2/V4。',
       'SIF 为粗尺度混合观测，未拆成独立人工林/天然林观测；2018 年 1–4 月真实无源观测。最后 2020 合成期源结束边界未明确，保留并标记不适合严格无未来支持分析。',
       '日平均气温和露点推导 VPD 是非线性近似；GPP 日均量只是合成期平均率。',
       'SRTM 为静态表面高程，坡度使用真实米制距离及有效邻域。Hansen 只保留年度损失编码，不能推断原因或精确日日期。',
       'Hansen 后于观测年的原始损失编码只作来源证据；2021–2025 编码和 post_2020_loss_area_m2 不得用于 1990–2020 的预测、控制变量或样本筛选。年度事件应使用对应年度 annual_loss_area_m2。',
       '地理报告使用明确坐标分区和 1° 空间块；未取得母论文的可验证气候区边界，不能声称复制其气候区分层。100 个独立网格/类仅是覆盖预警。',
       'Google 和选定下载仍依赖已验证的 SSH 反向代理；Cloud Monitoring 用量读取返回权限范围不足，当前不能伪报剩余 EECU。']
    text=['# Stage 1C 正式研究数据建设进度报告','',f'快照 UTC：{stamp}','',
      '**FINAL_DATASET_PARTIAL：服务器主执行环境已启用；全国处理未完成，尚未冻结或通过最终验收。**','',
      f'获取范围：{n:,} 个 ERA5 原生网格；历史并集内 {g:,} 个森林分组。实际年度样本仍须按严格历史森林身份和面积规则筛选。','',
      '| 逻辑表 | 已发布行数 |','|---|---:|']
    text += [f'| {table} | {counts[table]:,} |' for table in TABLES]
    text += ['',f'已发布生态日期 {len(eco)}/828，火灾月份 {len(fire)}/242，土地覆盖年度 {len(lc)}/18。SIF 既定 123 期处理完成：{sif.get("processing_calendar_complete",False)}。',
      'D2 预期 465,138,570 行；D3/D4/共同支持预期 39,362,292 行。时间覆盖详见 `data/metadata/final_dataset_v1/temporal_coverage.csv`。','',
      '已通过：服务器迁移 SHA-256、历史检查点恢复、原有测试及新增验证、全国 CVP 面积与 MODIS 跨瓦片守恒、原生静态像元面积和米制坡度工程门槛。',
      '并行执行：气象获取、生态流式读取、2014 GPP 同版本修复、土地覆盖年度、火灾月份、必要静态源下载及地形/损失聚合。D2、GPP 修复与 D6 共享全局 GEE 限流；当前恢复状态见性能报告。','',
      '## 当前限制','']+[f'- {s}' for s in limitations]
    text += ['',f'正式数据目标路径：`{BASE}`。', '来源、权重、原生数组校验、部分处理结果及失败记录均保留；原始数据与认证信息不提交 Git。','']
    (REPORT/'stage1c_final_report.md').write_text('\n'.join(text),encoding='utf-8')
    (REPORT/'final_dataset_readiness.md').write_text('# 正式数据就绪验收\n\nFINAL_DATASET_PARTIAL\n\n'+f'快照：{stamp}。全国日历和质量验收未完成，frozen=false；后续实验接口必须拒绝默认读取。\n\n未完成处理不计为自然缺测。\n',encoding='utf-8')
    (REPORT/'national_data_coverage.md').write_text('# 全国数据覆盖\n\n'+f'快照：{stamp}。完整年度时间表见 `data/metadata/final_dataset_v1/temporal_coverage.csv`；地理分区和独立空间块统计分别见 `spatial_coverage.csv` 与 `spatial_block_coverage.parquet`。\n\n'+coverage.to_string(index=False)+'\n\n统计为历史获取并集，尚不代表全部年度均具备通过 QA 的有效观测。母论文气候区边界未验证；坐标分区不可替代气候区。\n',encoding='utf-8')
    (REPORT/'final_dataset_limitations.md').write_text('# 正式数据限制\n\n'+'\n\n'.join('- '+s for s in limitations)+'\n',encoding='utf-8')
    project_bytes=size(ROOT);dataset_bytes=sum(r['bytes'] for r in inventory);disk=shutil.disk_usage(ROOT)
    storage={'snapshot_utc':stamp,'server_project_bytes':project_bytes,'published_table_bytes':dataset_bytes,'disk_free_bytes':disk.free,'project_budget_gib':250,'minimum_free_gib':40,'local_preserved_snapshot_also_counted_by_runtime_budget':True}
    save_json(FROZEN/'storage_snapshot.json',storage)
    (REPORT/'final_storage_report.md').write_text('# 存储报告\n\n'+f'快照：{stamp}\n\n服务器项目 {project_bytes/1024**3:.3f} GiB；已发布逻辑表 {dataset_bytes/1024**3:.3f} GiB；磁盘剩余 {disk.free/1024**3:.3f} GiB。\n\n运行时预算同时计入迁移前本地保留快照与临时预留，执行 250 GiB 上限、40 GiB 最低磁盘保留。没有删除已有原始数据。\n',encoding='utf-8')
    print(json.dumps(status,indent=2))

if __name__=='__main__':main()
