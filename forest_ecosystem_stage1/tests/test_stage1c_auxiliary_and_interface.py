import sys,datetime as dt
from pathlib import Path
import numpy as np,pandas as pd,pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
from stage1c_auxiliary import burn_stats,categorical_stats
from final_dataset import assert_historical_identity,interval_links,require_version
from stage1c_static_geometry import native_slope
from affine import Affine

def test_monthly_burn_rejects_out_of_month_and_unknown_observations():
    raw={'Burn_Date':np.array([[0,185,300,0,32767]]),'QA':np.array([[3,3,3,0,255]])}
    w=pd.DataFrame({'pixel_index':range(5),'group_index':[0,0,0,1,1],'area_m2':[1,9,2,4,5]})
    f=burn_stats(raw,w,np.array([0,1]),np.array([0,0,0,1,1]),'2003-07-01').set_index('group_index')
    assert f.loc[0,'valid_observed_area_m2']==10
    assert f.loc[0,'burned_area_sum_m2']==9
    assert f.loc[0,'burn_doy_min']==185
    assert f.loc[1,'valid_observed_area_m2']==0 and pd.isna(f.loc[1,'burn_doy_min'])

def test_categorical_area_never_averages_class_codes():
    w=pd.DataFrame({'pixel_index':range(4),'group_index':[0]*4,'area_m2':[1,9,2,3]})
    f=categorical_stats(np.array([[1,5,17,0]]),np.array([[0,2,3,0]]),w,np.array([0]),np.zeros(4,dtype=int)).iloc[0]
    assert f.classified_valid_area_m2==10 and f.lc_1_area_m2==1 and f.lc_5_area_m2==9
    assert sum(f[f'lc_{i}_area_m2'] for i in range(1,18))==10

def test_forest_identity_never_uses_current_or_future_map():
    assert_historical_identity(pd.DataFrame({'date':['2005-01-01','2006-01-01'],'forest_map_year':[2000,2005]}))
    with pytest.raises(ValueError,match='Future'):assert_historical_identity(pd.DataFrame({'date':['2005-01-01'],'forest_map_year':[2005]}))

def test_interval_links_preserve_actual_overlap_and_exclude_unknown_source_end():
    eco=pd.DataFrame({'date':['2020-12-18','2020-12-26'],'period_start':['2020-12-18','2020-12-26'],'period_end':['2020-12-25','2020-12-31']})
    sif=pd.DataFrame({'date':['2020-12-22','2020-12-26'],'period_start':['2020-12-22','2020-12-26'],'period_end':['2020-12-29','2020-12-31'],'year_end_source_bound_not_explicit':[False,True]})
    result=interval_links(eco,sif)
    assert result.overlap_days.tolist()==[4,4]
    assert result.sif_date.eq('2020-12-22').all() and not result.forest_specific_observation.any()

def test_partial_dataset_refuses_scientific_access():
    version=require_version(allow_partial_for_audit=True)
    if not version.get('frozen'):
        with pytest.raises(RuntimeError,match='Scientific access'):require_version()

def test_native_slope_requires_finite_neighbours():
    arr=np.ones((5,5));af=Affine(1/3600,0,110,0,-1/3600,30)
    assert np.all(native_slope(arr,af)==0)
    arr[1,2]=np.nan
    assert np.isnan(native_slope(arr,af)[1,1])
