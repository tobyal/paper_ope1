from pathlib import Path
import json,pickle
import pandas as pd
from ecofm.config import ROOT,load,digest

def test_actual_synthetic_outputs_and_audit():
    latest=ROOT/'reports/latest_synthetic.txt'
    assert latest.exists(), 'Run the real synthetic integration pipeline before delivery tests'
    run=Path(latest.read_text()); m=json.loads((run/'manifest.json').read_text())
    assert m['data_mode']=='synthetic' and m['leakage_audit']['status']=='PASS'
    assert m['stages']['evaluate']['status']=='SYNTHETIC_SMOKE'
    assert m['retrieval']['status']=='PASS'
    for path in ['data/samples.parquet','data/drought_events.parquet','data/eco_events.parquet','data/split_manifest.parquet','predictions/predictions.parquet','retrieval/retrieval_audit.parquet','scenarios/scenario_manifest.parquet','tables/model_metrics.csv','tables/ablation_metrics.csv','tables/science_results.csv','tables/counterfactual_results.csv','tables/robustness.csv','reports/round1_report.md']:
        assert (run/path).is_file(),path
    selected=pd.read_parquet(run/'retrieval/retrieval_audit.parquet')
    assert not selected.loc[selected.selected.fillna(False),'reason'].ne('eligible').any()
    assert m['scientific_claims_permitted'] is False

def test_real_blocked_no_synthetic_substitution():
    run=Path((ROOT/'reports/latest_real.txt').read_text()); m=json.loads((run/'manifest.json').read_text())
    assert m['data_mode']=='real' and m['stages']['prepare']['status']=='BLOCKED'
    assert not (run/'data/eco_series.parquet').exists()
    table=pd.read_csv(run/'tables/science_results.csv')
    assert set(table.status)=={'BLOCKED'} and table.n_real_samples.eq(0).all()

def test_config_changes_invalidate_cache():
    a=load(ROOT/'configs/smoke.yaml'); b=load(ROOT/'configs/smoke.yaml')
    b['ecology']['recovery_ratio']=.95
    assert digest(a)!=digest(b)

def test_actual_supported_topk_and_response_free_keys():
    from ecofm.retrieval import safe_reason
    import numpy as np
    run=Path((ROOT/'reports/latest_synthetic.txt').read_text())
    with (run/'rag.pkl').open('rb') as f: rag=pickle.load(f)
    with (run/'windows.pkl').open('rb') as f: inputs,_,_,_=pickle.load(f)
    found=False
    for query in [x for x in inputs if x.meta['split']=='test']:
        donors,w,_=rag.retrieve_for_prediction(query)
        if not donors: continue
        found=True
        assert len(donors)<=5 and np.isclose(w.sum(),1)
        eligible=[]
        for donor in rag.donors:
            if safe_reason(query,donor.input): continue
            distances=rag.distance(query,donor.input)
            if np.isfinite(list(distances.values())).all() and max(distances.values())<=rag.cfg['retrieval']['group_caliper'] and rag.combine(distances)<=rag.threshold:
                eligible.append((rag.combine(distances),donor.input.window_id))
        eligible.sort()
        ids=[d.input.window_id for d in donors]
        assert ids==[item[1] for item in eligible[:5]]
        for donor in rag.donors: donor.anomaly[:]=np.arange(12)*1000
        after,_,_=rag.retrieve_for_prediction(query)
        assert [d.input.window_id for d in after]==ids
        break
    assert found, 'Actual smoke run must exercise at least one supported retrieval'
