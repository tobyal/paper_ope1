"""Cross-platform path security and scientific aggregation regression cases."""
import json,sys
from pathlib import Path
import numpy as np,pandas as pd,pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
from runtime_paths import resolve_historical_path
from stage1c_moments import merge_moments
from stage1c_climate import pentads,derive,BANDS

def test_historical_path_mapping_is_explicit_and_confined(tmp_path,monkeypatch):
    config=tmp_path/'mapping.json';dest=tmp_path/'data'
    config.write_text(json.dumps({'mappings':[{'source_prefix':'E:/old/project','target_prefix':str(dest)}]}))
    monkeypatch.setenv('FOREST_PATH_MAP',str(config))
    assert resolve_historical_path('E:\\old\\project\\data.parquet')==dest/'data.parquet'
    with pytest.raises(ValueError,match='traversal'):resolve_historical_path('E:/old/project/../escape')
    if sys.platform!='win32':
        with pytest.raises(ValueError,match='Unmapped'):resolve_historical_path('F:/unregistered/file')

def test_disjoint_merge_uses_moments_and_rejects_duplicate_pixels():
    def frame(w,x):return pd.DataFrame([dict(grid_id='g',forest_type='natural',forest_map_year=2000,
        weight_sum=w,weighted_sum=w*x,weighted_sum_of_squares=w*x*x,evi_target_area_m2=10,
        evi_valid_area_m2=w,evi_valid_pixel_count=1,qa_rejected_pixel_count=0,source_supported_area_m2=w)])
    a=frame(1,2);b=frame(9,4)
    sources=[{'source_window_id':'a','crs':'native','bounds':[0,0,1,1]}, {'source_window_id':'b','crs':'native','bounds':[1,0,10,1]}]
    result=merge_moments([a,b],'evi',sources).iloc[0]
    assert result.evi_weighted_mean==pytest.approx(3.8)
    assert result.evi_weighted_std==pytest.approx(.6)
    with pytest.raises(ValueError,match='Repeated'):merge_moments([a,a],'evi',[sources[0],sources[0]])
    overlap=sources[1]|{'bounds':[.5,0,10,1]}
    with pytest.raises(ValueError,match='Overlapping'):merge_moments([a,b],'evi',[sources[0],overlap])

def test_leap_year_end_and_missing_days_are_explicit():
    dates=pd.date_range('2020-12-26','2020-12-31').strftime('%Y-%m-%d')
    data=pd.DataFrame({'grid_id':'g','date':dates,**{b:np.ones(6) for b in BANDS}})
    f=derive(data);f.loc[2,'rootzone_soil_moisture']=np.nan
    result=pentads(f,2020).iloc[0]
    assert result.period_days==6 and result.calendar_complete
    assert result.rootzone_soil_moisture_valid_days==5
    assert pd.isna(result.rootzone_soil_moisture_mean)
    assert result.precipitation_mm_sum==6000
    incomplete=pentads(f.drop(index=0),2020).iloc[0]
    assert not incomplete.calendar_complete and pd.isna(incomplete.temperature_c_mean)
