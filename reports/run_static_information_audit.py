"""Independent post-smoke interface audit, not an ecological scenario experiment."""
from pathlib import Path
import copy,json,pickle,time,sys
import numpy as np
import pandas as pd
from ecofm.config import ROOT,digest,write_json
from ecofm import models,evaluation

def main():
    parent=Path((ROOT/'reports/latest_synthetic.txt').read_text())
    manifest=json.loads((parent/'manifest.json').read_text())
    import yaml
    cfg=yaml.safe_load((parent/'config_resolved.yaml').read_text())
    code=digest(Path(__file__))
    run_id='static_information_audit_'+digest({'parent':manifest['cache_key'],'code':code})[:10]
    folder=ROOT/'artifacts/synthetic'/run_id
    folder.mkdir(parents=True,exist_ok=True)
    with (parent/'windows.pkl').open('rb') as f: X,Y,_,_=pickle.load(f)
    with (parent/'predictions.pkl').open('rb') as f: original=pickle.load(f)
    parts={s:([copy.deepcopy(x) for x in X if x.meta['split']==s],[y for x,y in zip(X,Y) if x.meta['split']==s]) for s in ['train','val','test']}
    test,targets=parts['test']; perturbed=copy.deepcopy(test)
    for x in perturbed:
        x.static_cov[0]=1-x.static_cov[0]
        x.static_cov[1]+=500
        x.static_cov[2]+=15
    fm=models.Moirai(cfg,folder/'Moirai_static_perturbation')
    changed=fm.predict(perturbed)
    baseline=original[('A3_Moirai','test')]
    delta=changed-baseline
    rows=[]; pp=[]
    evidence={'data_mode':'synthetic','run_id':run_id,'status':'SYNTHETIC_SMOKE','parent_run_id':manifest['run_id'],'source_sha256':code,'purpose':'Numerical static-channel information audit, not a scientifically supported forest scenario','static_fields_perturbed':['forest_code','elevation_m','slope_deg'],'same_order_seed':42,'maximum_absolute_prediction_difference':float(np.max(np.abs(delta))),'mean_absolute_prediction_difference':float(np.mean(np.abs(delta))),'nonzero_numerical_sensitivity_detected':bool(np.max(np.abs(delta))>1e-6),'interpretation':'A prediction difference does not prove meaningful static encoding. Constant channels are internally centred; numerical precision may also contribute. Dynamic-only baseline controls are therefore reported.','real_ecological_claim':False}
    for split,(xx,_) in parts.items():
        for x in xx: x.static_cov[:]=0
    for method in [models.XGBoost(cfg),models.BiGRU(cfg)]:
        name=method.name+'_no_static'; target=folder/name; target.mkdir(exist_ok=True)
        t=time.perf_counter(); method.fit(*parts['train'],*parts['val'],target)
        for split in ['val','test']:
            xx,yy=parts[split]; pred=method.predict(xx)
            table,per=evaluation.evaluate_predictions(xx,yy,pred,name,cfg)
            table['scope']='same_windows_dynamic_information_only'; table['elapsed_seconds']=time.perf_counter()-t
            rows.append(table)
            for i,x in enumerate(xx):
                for h in range(12): pp.append({'window_id':x.window_id,'model':name,'split':split,'horizon':h+1,'observed':yy[i].future_evi[h,0],'prediction':pred[i,h],'mask':bool(yy[i].future_mask[h,0]),'data_mode':'synthetic','run_id':run_id})
    m,_=evaluation.evaluate_predictions(test,targets,baseline,'A3_Moirai',cfg); m['scope']='broadcast_static_values_tested_for_information_loss'; rows.append(m)
    table=pd.concat(rows,ignore_index=True); table['run_id']=run_id; table.to_csv(folder/'static_fairness_metrics.csv',index=False)
    pd.DataFrame(pp).to_parquet(folder/'static_fairness_predictions.parquet',index=False)
    np.savez(folder/'static_perturbation_predictions.npz',base=baseline,perturbed=changed,delta=delta)
    evidence['artifacts_sha256']={str(p.relative_to(folder)):digest(p) for p in folder.rglob('*') if p.is_file()}
    write_json(folder/'manifest.json',evidence)
    write_json(ROOT/'reports/static_information_audit.json',evidence)
    (ROOT/'reports/latest_static_audit.txt').write_text(str(folder))
    table.to_csv(ROOT/'reports/static_fairness_metrics.csv',index=False)
    print(json.dumps(evidence,indent=2))
if __name__=='__main__': main()
