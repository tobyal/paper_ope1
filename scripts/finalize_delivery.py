"""Create delivery summaries from actual persisted results; no imputed results."""
from pathlib import Path
import json,hashlib,xml.etree.ElementTree as ET
import pandas as pd
from ecofm.config import ROOT,digest,write_json
from ecofm.reporting import md_table

def main():
    roots={m:Path((ROOT/f'reports/latest_{m}.txt').read_text()) for m in ['synthetic','real']}
    manifests={m:json.loads((p/'manifest.json').read_text()) for m,p in roots.items()}
    xml=ET.parse(ROOT/'reports/pytest_results.xml')
    suites=list(xml.getroot().iter('testsuite'))
    counts={k:sum(int(s.attrib.get(k,0)) for s in suites) for k in ['tests','failures','errors','skipped']}
    counts['passed']=counts['tests']-counts['failures']-counts['errors']-counts['skipped']
    failures=[{'name':case.attrib.get('name'),'message':failure.attrib.get('message'),'log':failure.text} for case in xml.getroot().iter('testcase') for failure in list(case) if failure.tag in ['failure','error']]
    test_report='# Actual pytest report\n\nCommand: `CUDA_VISIBLE_DEVICES=2 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 .venv/bin/python -m pytest -q --junitxml=reports/pytest_results.xml`\n\n'+md_table(pd.DataFrame([counts]))+'\nActual JUnit: reports/pytest_results.xml. Complete stdout/stderr: reports/round1_final_execution.log. Initial 46-test run and failed prior report-generation attempt remain preserved.\n\n'+json.dumps(failures,indent=2)
    (ROOT/'reports/test_report.md').write_text(test_report)
    gates=pd.DataFrame([{'Gate':g,'synthetic_engineering':manifests['synthetic'].get('gates',{}).get(g,'NOT_RUN'),'real_research':manifests['real'].get('gates',{}).get(g,'NOT_RUN')} for g in ['G0','G1','G2','G3','G4','G5','G6']])
    metrics=pd.read_csv(roots['synthetic']/'tables/model_metrics.csv')
    main_metrics=metrics.loc[(metrics.split=='test')&(metrics.stratum=='all')]
    cf=pd.read_parquet(roots['synthetic']/'scenarios/scenario_manifest.parquet')
    cf_counts=cf.groupby(['contrast_id','scenario_status']).size().reset_index(name='records')
    partial=manifests['real'].get('public_partial_data',{})
    quality='# Data quality and cohort flow\n\n## Actual real public partial data\n\n'+json.dumps(partial,indent=2)+'\n\nNo PF/NF origin label, verified .061 collection or 1981–2020 climate. Complete main-study real samples=0.\n\n'
    if (roots['real']/'data/real_partial_quality.csv').exists(): quality+=md_table(pd.read_csv(roots['real']/'data/real_partial_quality.csv'))
    quality+='\n## Synthetic engineering cohort\n\n'+json.dumps(manifests['synthetic'].get('data_counts',{}),indent=2)+'\n\n'+json.dumps(manifests['synthetic'].get('window_exclusions',{}),indent=2)
    eco=pd.read_parquet(roots['synthetic']/'data/eco_events.parquet')
    summary=eco.groupby(['forest_type','fd_sd']).agg(events=('eco_event_id','size'),cumulative_coverage=('loss_cum',lambda v:v.notna().mean()),recovered=('censor_flag',lambda v:v.eq('recovered').mean()),no_loss=('censor_flag',lambda v:v.eq('no_detectable_loss').mean()),censored_or_uncertain=('censor_flag',lambda v:(~v.isin(['recovered','no_detectable_loss'])).mean())).reset_index()
    quality+='\n\n'+md_table(summary)+'\nSynthetic values are not evidence about forests. QA/area thresholds and actual days are not relaxed to manufacture support.\n'
    (ROOT/'reports/data_quality_report.md').write_text(quality)
    report=(roots['synthetic']/'reports/round1_report.md').read_text()
    insertion='\n实际交付核验：\n\n'+md_table(gates)+'\n'+md_table(pd.DataFrame([counts]))+'\n真实部分数据：'+json.dumps(partial,ensure_ascii=False)+'\n\n完整真实主实验仍为 BLOCKED，不以合成 Gate 替代。\n'
    report=report.replace('## 1. 执行摘要','## 1. 执行摘要\n'+insertion,1)
    diagnosis='\n实际合成工程结果（仅此生成过程，不是森林性能或科学证据）：XGBoost 的误差低于 Moirai；EcoRAG 未超过同一安全候选集的随机检索。本轮没有证明基础模型或生态距离的额外价值，负结果完整保留。\n\n'+md_table(main_metrics,['model','mae','rmse','macro_anomaly_mae','coverage','supported_window_fraction'])
    report=report.replace('## 6. 科学观测结果',diagnosis+'\n## 6. 科学观测结果',1)
    report=report.replace('## 8. 鲁棒性与局限',md_table(cf_counts)+'\n## 8. 鲁棒性与局限',1)
    report+='\n## 交付索引与未完成事项\n\n- 总测试报告：reports/test_report.md。\n- 数据质量：reports/data_quality_report.md。\n- 真实数据阻塞：reports/data_acquisition_blockers.md。\n- 逐项执行矩阵：reports/p0_compliance.csv。\n- 完整合成产物：'+str(roots['synthetic'])+'。\n- 真实状态/部分QA产物：'+str(roots['real'])+'。\n- 本轮首次报告序列化失败已修复，失败 traceback 未删除；最终代码使用新哈希重新运行。\n- 仍需真实CVP文档/栅格、合法地图年份和原始面积校验、GEE项目或等价ERA5/MODIS/SRTM数据。\n- 真实导出/导入和S模型性能未经实际数据验证，不能把代码存在当成通过G1/G6。P1/P2未运行。\n'
    (ROOT/'round1_report.md').write_text(report,encoding='utf-8')
    (ROOT/'reports/round1_report.md').write_text(report,encoding='utf-8')
    status=[]
    for i,name in [('E01','data_ecology_QA'),('E02','observed_metrics_pairing'),('E03','baselines_real_checkpoint_on_synthetic'),('E04','EcoRAG_B0_B4'),('E05','B5_B6'),('E06','history_23_46_69'),('E07','CF0_CF1_CF2_CF4'),('E08','observed_interaction_regression'),('E09','recovery_and_drought_definition'),('E10','spatial_and_extreme')]:
        status.append({'id':i,'task':name,'priority':'P0','synthetic_status':'SYNTHETIC_SMOKE' if i!='E10' else 'SYNTHETIC_SMOKE_extreme; INSUFFICIENT_SUPPORT_S','real_status':'BLOCKED','reason':'No complete verified real cohort; scenario common support is separately reported'})
    status.extend([{'id':'E11','task':'adaptation_extra_products','priority':'P1','synthetic_status':'NOT_RUN','real_status':'NOT_RUN'},{'id':'E12','task':'ARM_DoFlow','priority':'P2','synthetic_status':'NOT_RUN','real_status':'NOT_RUN'}])
    pd.DataFrame(status).to_csv(ROOT/'reports/p0_compliance.csv',index=False)
    # Export convenient top-level tables while retaining authoritative run artifacts.
    for name in ['model_metrics.csv','ablation_metrics.csv','science_results.csv','counterfactual_results.csv','robustness.csv','history_length_metrics.csv']:
        frame=pd.read_csv(roots['synthetic']/'tables'/name)
        frame.to_csv(ROOT/'reports'/('synthetic_'+name),index=False)
    integrity={}
    for mode,m in manifests.items():
        mismatches=[name for name,sha in m['code_hashes'].items() if not (ROOT/name).exists() or digest(ROOT/name)!=sha]
        artifact_mismatches=[name for name,info in m.get('artifact_status',{}).items() if info.get('sha256') and (not (roots[mode]/name).exists() or digest(roots[mode]/name)!=info['sha256'])]
        integrity[mode]={'code_mismatches':mismatches,'artifact_mismatches':artifact_mismatches,'status':'PASS' if not mismatches and not artifact_mismatches else 'FAILED'}
    write_json(ROOT/'reports/delivery_integrity.json',integrity)
    print(json.dumps({'tests':counts,'gates':gates.to_dict('records'),'integrity':integrity},indent=2))
    if counts['failures'] or counts['errors'] or any(v['status']!='PASS' for v in integrity.values()): raise SystemExit(1)
if __name__=='__main__': main()
