import pandas as pd
from ecofm.data import calendar,hydro_slots,make_pentads
import numpy as np

def test_leap_and_native_slots():
    slots=calendar(2019,2020,16,'slot')
    assert slots.groupby('year').size().tolist()==[23,23]
    assert slots.groupby('year').n_days.sum().tolist()==[365,366]
    assert slots.groupby('year').tail(1).n_days.tolist()==[13,14]
    assert slots.end_exclusive.iloc[22]==slots.start.iloc[23]

def test_pentad_cross_year():
    p=calendar(2019,2020,5,'pentad')
    assert len(p)==146
    assert p.groupby('year').tail(1).n_days.tolist()==[5,6]
    assert p.end_exclusive.iloc[72]==p.start.iloc[73]

def test_half_open_origin():
    s=calendar(2020,2020,16,'slot'); date=s.start.iloc[1]
    assert ((s.start<=date)&(s.end_exclusive>date)).sum()==1

def test_future_five_day_average_cannot_enter_history():
    dates=pd.date_range('1981-01-01','2020-12-31')
    a=pd.DataFrame({'grid_id':'g','date':dates,'sm_0_100':.3,'pre_mm':1.,'t_c':15.,'vpd_kpa':1.})
    before=hydro_slots(a,make_pentads(a))
    # January 17 is outside first native MODIS slot, even if in the same pentad.
    a.loc[a.date.between('2019-01-17','2019-01-20'),'sm_0_100']=.01
    after=hydro_slots(a,make_pentads(a))
    columns=['sm_mean','sm_min','sm_pct_mean','sm_pct_min','sm_decline_max']
    pd.testing.assert_frame_equal(before.loc[before.slot_id=='2019-01',columns],after.loc[after.slot_id=='2019-01',columns])
