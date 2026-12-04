"""Derive supplementary coverage/resources and attach actual interface diagnostics."""
from pathlib import Path
import json,pickle
import numpy as np
import pandas as pd
from ecofm.config import ROOT,digest,write_json
from ecofm.reporting import md_table

def main():
    parent=Path((ROOT/'reports/latest_synthetic.txt').read_text())
    m=json.loads((parent/'manifest.json').read_text())
    with (parent/'windows.pkl').open('rb') as f: X,_,_,_=pickle.load(f)
    with (parent/'supports.pkl').open('rb') as f: supports=pickle.load(f)
    rows=[]
    for (model,split),sup in supports.items():
        xx=[x for x in X if x.meta['split']==split]
        strata={'all':np.ones(len(xx),bool),'event':np.array([bool(x.meta['event_id']) for x in xx]),'non_event':np.array([not x.meta['event_id'] for x in xx])}
        for ft in ['PF','NF']:
            for fd in ['FD','SD']: strata[ft+'_'+fd]=np.array([x.meta['forest_type']==ft and x.meta['fd_sd']==fd for x in xx])
        for label,mask in strata.items():
            rows.append({'model':model,'split':split,'stratum':label,'n_windows':int(mask.sum()),'supported_windows':int(sup[mask].any(axis=1).sum()),'supported_window_fraction':float(sup[mask].any(axis=1).mean()) if mask.any() else np.nan,'supported_slot_fraction':float(sup[mask].mean()) if mask.any() else np.nan,'data_mode':'synthetic','run_id':m['run_id']})
    pd.DataFrame(rows).to_csv(ROOT/'reports/support_coverage_by_stratum.csv',index=False)
    evidence=json.loads((parent/'reports/moirai_test_evidence.json').read_text())
    resources=[]
    for row in m['model_statuses']:
        row=row.copy(); row.update(data_mode='synthetic',run_id=m['run_id'],timing_scope='fit_or_checkpoint_smoke_plus_validation_and_test_inference')
        if row['model']=='A3_Moirai': row.update(params=evidence['parameters'],trainable_params=evidence['trainable_parameters'],peak_cuda_bytes=evidence['peak_cuda_bytes'])
        elif row['model']=='A0_Seasonal': row.update(params=0,trainable_params=0,peak_memory_status='NOT_MEASURED')
        elif row['model']=='A2_BiGRU': row.update(trainable_params=row['params'],peak_memory_status='NOT_MEASURED')
        else: row.update(parameter_count_status='NA_tree_ensemble',peak_memory_status='NOT_MEASURED')
        resources.append(row)
    pd.DataFrame(resources).to_csv(ROOT/'reports/model_resource_usage.csv',index=False)
    static=json.loads((ROOT/'reports/static_information_audit.json').read_text())
    df=pd.read_csv(ROOT/'reports/static_fairness_metrics.csv')
    df=df.loc[(df.stratum=='all')&(df.split=='test')]
    text='''\n### 5.1 补充接口与等信息对照审计\n\n官方内部归一化会中心化广播常量通道。实际改变 forest_code/海拔/坡度后，预测平均绝对变化为 '''+str(static['mean_absolute_prediction_difference'])+'，最大变化为 '+str(static['maximum_absolute_prediction_difference'])+'''。这只是数值敏感性，**不能证明可靠的静态语义编码**，也不是森林类型生态效应。为避免信息量误解，另训练相同窗口、动态信息相同且去掉静态数值的 XGBoost/Bi-GRU，结果如下（全部 SYNTHETIC_SMOKE）：\n\n'''+md_table(df,['model','mae','rmse','coverage'])+'''\n完整补充实验及独立代码哈希见 reports/static_information_audit.json、reports/run_static_information_audit.py 与对应 artifacts/synthetic/static_information_audit_*。此限制需要真实数据和专门静态编码验证后解决。\n\n主 model_metrics.csv 中 supported_* 字段为**各 split 的全局支持率**；精确 PF/NF×FD/SD 和事件/非事件支持率见 reports/support_coverage_by_stratum.csv，不能将重复的全局数字当作细分支持率。参数/实际耗时/可测峰值见 reports/model_resource_usage.csv，未测量项保留 NOT_MEASURED。\n\n本轮未计算 CRPS 和时间相关的情景差异区间，不以逐点预测区间冒充。\n'''
    report=(ROOT/'round1_report.md').read_text()
    report=report.replace('## 6. 科学观测结果',text+'\n## 6. 科学观测结果',1)
    for p in [ROOT/'round1_report.md',ROOT/'reports/round1_report.md']: p.write_text(report)
    hashes={}
    for name,sha in m.get('checkpoint_hashes',{}).items():
        path=parent/name
        hashes[name]={'fit_stage_sha256':sha,'current_sha256':digest(path),'match':digest(path)==sha,'kind':'volatile_inference_metadata' if '/moirai/moirai_result.json' in name else 'saved_weights_or_scaler'}
    weight_mismatches=[k for k,v in hashes.items() if not v['match'] and v['kind']!='volatile_inference_metadata']
    write_json(ROOT/'reports/checkpoint_integrity.json',{'status':'PASS' if not weight_mismatches else 'FAILED','note':'Moirai result JSON is a changing call-evidence file; immutable per-stage evidence copies and official weight hash are separate. No model weights changed between scenarios.','files':hashes})
    write_json(ROOT/'reports/supplementary_provenance.json',{'data_mode':'synthetic','parent_run_id':m['run_id'],'script_sha256':digest(Path(__file__)),'static_audit_run_id':static['run_id'],'source_inputs':{str(p.relative_to(ROOT)):digest(p) for p in [parent/'windows.pkl',parent/'supports.pkl',parent/'manifest.json']},'derived_outputs':{str(p.relative_to(ROOT)):digest(p) for p in [ROOT/'reports/support_coverage_by_stratum.csv',ROOT/'reports/model_resource_usage.csv',ROOT/'round1_report.md']}})
    if weight_mismatches: raise RuntimeError(weight_mismatches)
    print('PASS supplemental coverage/resource/interface and checkpoint audit')
if __name__=='__main__': main()
