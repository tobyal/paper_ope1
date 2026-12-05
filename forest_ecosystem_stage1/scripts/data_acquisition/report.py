"""Active acquisition report; temporal completeness comes from a scoped manifest."""
import collections,csv,json
import pandas as pd
from common import *
from catalog import proofs

def run():
    items=proofs(False);active=[p for p in items if p['dataset'] in active_registry()]
    inventory=[{'dataset':p['dataset'],'dataset_id':p['dataset'],'original_dataset_id':p['original_dataset_id'],'product_version':p.get('product_version',REGISTRY.get(p['dataset'],{}).get('product_version','SOURCE_METADATA')),'filename':Path(p['path']).name,'path':p['path'],'actual_bytes':p['actual_bytes'],'sha256':p['sha256'],'publisher_checksum':p.get('checksum'),'status':p['status'],'active':p['dataset'] in active_registry(),'region_id':p.get('region_id','stage1a_sample')} for p in items]
    pd.DataFrame(inventory).to_csv(META/'file_inventory.csv',index=False)
    rows=[]
    coverage_path=REPORT/'continuous_pilot_coverage.csv'
    coverage=pd.read_csv(coverage_path).fillna('') if coverage_path.exists() else None
    auxiliary_path=REPORT/'auxiliary_continuous_coverage.csv'
    auxiliary=pd.read_csv(auxiliary_path) if auxiliary_path.exists() else None
    from forest_spatial_index import OUT
    folders={'D2':'era5_daily','D3':'evi_8day','D4':'gpp_8day','D6':'forest_attributes','D8':'disturbances','D10':'sif_native'}
    for key,spec in active_registry().items():
        selected=[p for p in active if p['dataset']==key];state_path=META/'status'/f'{key}.json';state=json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
        status_value=state.get('status','NOT_STARTED')
        if coverage is not None and key in set(coverage.dataset):
            subset=coverage[coverage.dataset==key]
            status_value='CONTINUOUS_PILOT_VERIFIED' if subset.complete.all() else 'PARTIAL_DOWNLOADED'
        if auxiliary is not None and key in set(auxiliary.dataset):
            status_value='CONTINUOUS_PILOT_VERIFIED' if auxiliary[auxiliary.dataset==key].complete.all() else 'PARTIAL_DOWNLOADED'
        rows.append({'dataset_id':key,'product_version':spec.get('product_version',spec.get('collection','SOURCE_METADATA')),'status':status_value,'verified_files':len(selected),'saved_bytes':sum(x['actual_bytes'] for x in selected),'scope':'seven five-year CVP native snapshots' if key=='D1' else 'see continuous_pilot_coverage.csv; Stage 1A windows are samples only','national_complete':key=='D1','legacy_included':False})
        paths=list((OUT/folders[key]).glob('year=*/*.parquet')) if key in folders else []
        rows[-1].update(raw_inventory_counts_only=True,structured_partitions=len(paths),structured_partition_bytes=sum(p.stat().st_size for p in paths),structured_rows=sum(len(pd.read_parquet(p,columns=['date'])) for p in paths))
    pd.DataFrame(rows).to_csv(REPORT/'data_availability.csv',index=False)
    lines=['# 数据获取报告 — Stage 1B','',f'更新（UTC）：{now()}。实际文件目录重新清点，Stage 1A 的固定样本数不作为连续覆盖判据。原始文件数量与体积仅为 raw 库存；结构化分区行数和字节数另外保存在 data_availability.csv。','','|数据|状态|原始文件|原始 GiB|','|---|---|---:|---:|']
    lines += [f"|{r['dataset_id']}|{r['status']}|{r['verified_files']}|{r['saved_bytes']/1024**3:.4f}|" for r in rows]
    legacy=[p for p in items if p['dataset']=='D1_legacy']
    lines += ['',f"Active 数据文件共 {len(active)} 个，原始文件合计 {sum(p['actual_bytes'] for p in active):,} 字节。另保留 D1_legacy {len(legacy)} 个归档，全部排除在 active D1 完成率之外。",'', 'D1 已改用 CVP v1.0：2=天然林，33=人工林，NoData=-128 为未知/未映射；七期独立原生仿射，不进行跨年数组索引堆叠。详见 d1_migration_report.md。','', 'D5 V2.0 和 V4.0 候选必须分开存放及统计，未获正式切换前不混用。D10 原文件复用，2018 年 1—4 月不补全。','', '连续覆盖须同时通过文件完整性、产品语义、预期日期、原生空间窗口和全部要求变量五项核验；存在文件不等于存在有效科学观测。完整连续状态见 continuous_pilot_report.md。','', '历史报告和元数据原样保存在 history/stage1a_ee594c2/。当前阶段只做数据建设，不训练、不计算正式干旱或恢复指标。']
    (REPORT/'data_acquisition_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    log('REPORTS_UPDATED',active_files=len(active),legacy_files=len(legacy),active_saved_bytes=sum(p['actual_bytes'] for p in active))

if __name__=='__main__':run()
