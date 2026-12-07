"""Describe complete D2 source coverage and retained anomalies, without imputation."""
import collections,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import pandas as pd
from common import ROOT,META,REPORT,hash_file,save_json,now
from stage1c_freeze_guard import require_unfrozen

def main():
    require_unfrozen()
    out=META/'final_dataset_v1';q=ROOT/'data/processed/final_research_dataset_v1/quality_control/national_audit'
    audit=json.loads((q/'last_audit.json').read_text());missing=collections.Counter();flags=collections.Counter();proofs=[]
    for path in sorted((ROOT/audit['partition_proof_directory']).glob('*.json')):
        row=json.loads(path.read_text())
        if row['table']!='climate_daily':continue
        if row['status']!='PASS':raise ValueError('Climate audit has not passed')
        missing.update(row['missing_fields']);flags.update(row['checks'])
        proofs.append({'path':row['path'],'data_sha256':row['sha256'],'audit_sha256':hash_file(path)})
    expected_parts=len(list((ROOT/'data/processed/final_research_dataset_v1/climate_daily').rglob('*.parquet')))
    if len(proofs)!=expected_parts:raise ValueError('Climate partition audits incomplete')
    paths=[out/'grid_coverage/climate'/f'{y}.parquet' for y in range(1981,2021)]
    coverage=pd.concat([pd.read_parquet(p) for p in paths],ignore_index=True)
    if not coverage.unprocessed_days.eq(0).all():raise ValueError('Unprocessed climate days remain')
    groups=coverage.groupby('grid_id')[['expected_days','processed_days','source_complete_days','processed_source_missing_days']].sum()
    if not groups.processed_days.eq(14610).all():raise ValueError('Climate time range incomplete')
    if int(groups.source_complete_days.sum())!=flags['all_source_variables_present_rows']:raise ValueError('Source field and grid coverage audits disagree')
    gaps=groups[groups.source_complete_days<groups.expected_days]
    result={'utc':now(),'status':'D2_COMPLETE_PROCESSING_SOURCE_LIMITATIONS_RETAINED','audit_revision':audit['audit_revision'],
        'grid_count':len(groups),'years':40,'days_per_grid':14610,'grid_days':int(groups.processed_days.sum()),'unprocessed_grid_days':0,
        'complete_seven_variable_grid_days':int(groups.source_complete_days.sum()),'grids_with_incomplete_source_fields':len(gaps),
        'incomplete_grids_without_any_complete_source_day':int(gaps.source_complete_days.eq(0).sum()),
        'missing_field_rows':dict(missing),'source_value_check_counts':dict(flags),
        'source_partition_audits':proofs,'coverage_files':[{'path':str(p.relative_to(ROOT)),'sha256':hash_file(p)} for p in paths],
        'cause_of_source_gaps':'Not inferred from location; source incompleteness retained.',
        'no_imputation':True,'no_domain_change':True,'does_not_assert_full_Stage1C_readiness':True}
    save_json(REPORT/'stage1c_climate_source_quality.json',result)
    lines=['# D2 全国气象源质量审计','',f'审计 UTC：{result["utc"]}。D2 的处理日历完整；这不代表全部 Stage 1C 已经就绪。','',
        f'- {len(groups):,} 个网格 × 14,610 天：{result["grid_days"]:,} 条记录；未处理记录为 0。',
        f'- 七个原始变量全部存在：{result["complete_seven_variable_grid_days"]:,} 条。',
        f'- {len(gaps)} 个网格存在源字段缺失，其中 {result["incomplete_grids_without_any_complete_source_day"]} 个网格在 1981–2020 年没有一天具备完整七变量。',
        f'- 保留的负 VPD 记录：{flags["negative_VPD_rows_retained"]:,}；保留的负降水记录：{flags["negative_precipitation_rows_retained"]:,}；土壤水分超出 0–1 的记录：{flags["soil_moisture_outside_0_1_rows_retained"]:,}。','',
        '各原始及派生字段的缺失条数：','',pd.Series(missing,name='missing_rows').to_string(),'',
        '源字段完整仅表示原始值存在，不等同于物理合理性或后续分析可用性。负 VPD 保留原值，并在质量审计中单独计数；日均温度和露点计算 VPD 具有近似性。本阶段不推断异常原因、不补值、不改变研究范围。需要完整气象历史的后续联合分析必须显式处理这些限制。','',
        'JSON 附件保存逐数据分区的文件 SHA-256、验收证据 SHA-256 和逐年覆盖文件 SHA-256。','']
    (REPORT/'stage1c_climate_source_quality.md').write_text('\n'.join(lines),encoding='utf-8')
    print('CLIMATE_SOURCE_QUALITY_REPORTED',len(proofs),len(groups),len(gaps),flush=True)

if __name__=='__main__':main()
