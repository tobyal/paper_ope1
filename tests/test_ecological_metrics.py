import numpy as np
import pandas as pd
import pytest
from ecofm.ecology import response_metrics,frozen_baseline

def calc(v,b=None,**kw):
    d=pd.date_range('2020-05-01',periods=len(v),freq='16D')
    return response_metrics(v,np.ones(len(v))*.5 if b is None else b,d,d+pd.Timedelta(days=16),d[0],d[4],**kw)

def test_loss_and_negative_gap():
    v=[.5,.3,.46,.47]+[.5]*8
    r=calc(v)
    assert r['loss_cum']==pytest.approx((.4+.08+.06)*16)
    assert r['resistance']==pytest.approx(.6)
    assert r['recovery_gap_lower']==-32 and r['recovery_gap_upper']==-16

def test_no_loss_not_zero_recovery():
    r=calc([.55]*12)
    assert r['resistance']>1 and r['censor_flag']=='no_detectable_loss' and np.isnan(r['recovery_lower_days'])

def test_low_baseline():
    r=calc([.05]*12,[.05]*12)
    assert np.isnan(r['loss_cum']) and np.isnan(r['resistance'])

def test_missing_not_zero_and_right_censor():
    r=calc([.3]*12,mask=[True]*8+[False]*4)
    assert np.isnan(r['loss_cum']) and 'censored' in r['censor_flag'] or r['censor_flag']=='missing_interval_uncertain'

def test_dormancy_and_competing_event():
    assert calc([.3]*12,growing=[True]*3+[False]*9)['censor_flag']=='dormant_interval_uncertain'
    assert calc([.3]*12,next_event=pd.Timestamp('2020-06-01'))['censor_flag']=='competing_drought'

def test_baseline_origin_frozen():
    starts=pd.to_datetime(['2001-01-01','2002-01-01','2003-01-01','2004-01-01'])
    s=pd.DataFrame({'slot_start':starts,'slot_end_exclusive':starts+pd.Timedelta(days=16),'year':[2001,2002,2003,2004],'slot_of_year':1,'evi':[.3,.4,.5,.99],'evi_valid':True})
    events=pd.DataFrame(columns=['start','end'])
    b=frozen_baseline(s,pd.Timestamp('2004-01-01'),[1],events)
    assert b.baseline.iloc[0]==.4 and b.n_years.iloc[0]==3
