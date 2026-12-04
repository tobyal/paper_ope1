import numpy as np
import pandas as pd
import pytest
from ecofm.ecology import drought_events,monthly_mpdd
from ecofm.data import percentile

def make_pentad(p,start='2000-12-17'):
    s=pd.date_range(start,periods=len(p),freq='5D')
    return pd.DataFrame({'grid_id':'g','start':s,'end_exclusive':s+pd.Timedelta(days=5),'n_days':5,'sm_percentile':p})

@pytest.mark.parametrize('p,count,kind',[
 ([50,39,18,10,12,15,22],1,'FD'),
 ([50,39,37,35,32,29,26,23,19,17,15,16,22],1,'SD'),
 ([50,30,10,25],0,None),
 ([50,39,30,25,35,45],0,None),
 ([50,40,30,20,20,25],1,'FD'),
 ([50,39,18,10,10,12,22],1,'FD'),
 ([50,39,18,10,12,np.nan,30],1,'FD'),
 ([50,39,18,10,12,15],1,'FD'),
 ([39,18,10,12,15,22],0,None),
])
def test_event_boundaries(p,count,kind):
    out=drought_events(make_pentad(p)); assert len(out)==count
    if count: assert out.fd_sd.iloc[0]==kind

def test_first_platform_minimum():
    p=make_pentad([50,39,18,10,10,12,22]); e=drought_events(p).iloc[0]
    assert e.first_min_date==p.start.iloc[3]

def test_exact_five_pp():
    e=drought_events(make_pentad([50,40,30,25,20,22])).iloc[0]
    assert e.rate_pp_per_pentad==5 and e.fd_sd=='FD'

def test_censored_and_repeat():
    e=drought_events(make_pentad([50,39,18,10,12,np.nan,55,39,18,10,12,15,22]))
    assert len(e)==2 and bool(e.censored.iloc[0]) and not bool(e.censored.iloc[1])

def test_midrank_ties_min_reference():
    assert percentile(2,[1]*5+[2]*10+[3]*5)==50
    assert np.isnan(percentile(2,[1,2,3]))

def test_cross_month_mpdd_no_double_count():
    e=drought_events(make_pentad([50,39,18,10,12,15,22]))
    d=pd.DataFrame({'grid_id':'g','date':pd.date_range('2000-12-01','2001-01-31'),'sm_0_100':.3})
    table=monthly_mpdd(pd.concat([e,e]),d)
    assert table.loc[table.fd_sd=='FD','drought_days'].sum()==25
