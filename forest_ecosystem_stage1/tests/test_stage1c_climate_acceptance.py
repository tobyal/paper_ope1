"""Reject cross-year calendar substitution and misleading completeness flags."""
import sys
from pathlib import Path
import pandas as pd
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))

def test_same_day_of_year_from_wrong_year_is_rejected(tmp_path,monkeypatch):
    import stage1c_quality_audit as q
    monkeypatch.setattr(q,'BASE',tmp_path);monkeypatch.setattr(q,'OUT',tmp_path/'audit')
    folder=tmp_path/'climate_daily/year=1981';folder.mkdir(parents=True)
    pd.DataFrame({'grid_id':['test'],'date':['1982-01-01'],'source_values_complete':[True]}).to_parquet(folder/'wrong.parquet')
    with pytest.raises(ValueError,match='year partition'):q.climate_coverage(pd.DataFrame({'grid_id':['test']}))

def test_false_completeness_flag_is_rejected(tmp_path,monkeypatch):
    import stage1c_quality_audit as q
    monkeypatch.setattr(q,'STATE',tmp_path/'audit')
    frame=q.derive(pd.DataFrame({'grid_id':['test'],'date':['1981-01-01'],**{c:[1.] for c in q.BANDS}}))
    frame['source_values_complete']=False
    path=tmp_path/'wrong.parquet';frame.to_parquet(path,index=False)
    with pytest.raises(ValueError,match='completeness flag'):q.audit_partition(path,'climate_daily',{'test'})
