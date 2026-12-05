"""Synthetic values below are isolated numerical fixtures, not research data."""
import sys,json,datetime as dt
from pathlib import Path
import numpy as np,pandas as pd,pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
from common import ROOT,REPORT,META,hash_file
from native_quality_control import evi,gpp,period,QC_SHA
from native_quality_control import observation_doy
from aggregate_evi import aggregate
from forest_spatial_index import map_year,grid_record,forest_pieces
from stream_stac import window_key
from rasterio.windows import Window
from processing_store import Store
from cache_safety import cleanup_temporary
from coverage_validation import check_calendar,expected_dates

def raw_evi():
    return dict(sur_refl_b01=np.array([[1000,2000]],dtype=np.int16),sur_refl_b02=np.array([[4000,5000]],dtype=np.int16),sur_refl_b03=np.array([[500,500]],dtype=np.int16),sur_refl_qc_500m=np.full((1,2),1<<30,dtype=np.uint32),sur_refl_state_500m=np.full((1,2),8,dtype=np.uint16),sur_refl_day_of_year=np.full((1,2),209,dtype=np.uint16))
def calc(a):return evi(a,dt.date(2003,7,28),dt.date(2003,8,4))
def weights():return pd.DataFrame(dict(pixel_index=[0,1],grid_id=['g','g'],forest_type=['natural','natural'],forest_map_year=[2000,2000],area_m2=[1.,3.]))
def targets():return [dict(grid_id='g',forest_type='natural',forest_map_year=2000,target_area_m2=4.)]

def test_01_real_raw_stream_values_equal():
    r=json.loads((REPORT/'streaming_validation_result.json').read_text());assert r['raw_values_equal'] and r['qa_sha256']==QC_SHA and r['pairs']==8
def test_02_evi_scale_once():
    v,_,_=calc(raw_evi());assert v[0,0]==pytest.approx(2.5*(.4-.1)/(.4+6*.1-7.5*.05+1))
def test_03_nonlinear_before_aggregation():
    v,m,_=calc(raw_evi());a=aggregate(v,m,weights(),targets(),'evi');expected=(v[0,0]+3*v[0,1])/4
    assert a.evi_weighted_mean.iloc[0]==pytest.approx(expected)
    r=(.1+3*.2)/4;n=(.4+3*.5)/4;b=.05;assert abs(expected-2.5*(n-r)/(n+6*r-7.5*b+1))>1e-4
def test_04_gpp_units_period():
    v,m,_=gpp(dict(Gpp_500m=np.array([[1000,32761]]),Psn_QC_500m=np.array([[0,0]])));assert v[0,0]==.1 and not m[0,1]
    item=dict(properties=dict(start_datetime='2020-12-26',end_datetime='2020-12-31'));assert period(item)[2]==6
    nominal=dict(properties=dict(start_datetime='2003-12-27',end_datetime='2004-01-03'));assert period(nominal)[2]==5

def test_mod09_crossyear_and_source_date_discrepancy():
    item=dict(id='MOD09A1.A2008361.h28v06.061.test',properties=dict(start_datetime='2008-12-26',end_datetime='2009-01-01'))
    assert period(item)==(dt.date(2008,12,26),dt.date(2009,1,2),8)
    item['properties']['end_datetime']='2008-12-31'
    with pytest.raises(ValueError):period(item)

def test_doy_unwrap_excludes_fill_and_impossible_days():
    d,v=observation_doy(np.array([0,1,2,3,4,360,361,365,366,65535]),dt.date(2003,12,27),dt.date(2004,1,3))
    assert d.tolist()==[0,366,367,368,4,360,361,365,366,65535]
    assert v.tolist()==[False,True,True,True,False,False,True,True,False,False]
    assert (v&(d<=365)).tolist()==[False,False,False,False,False,False,True,True,False,False]

def test_evi_yearend_valid_next_year_observation():
    a=raw_evi();a['sur_refl_day_of_year'][:]=[2,0]
    _,valid,qc=evi(a,dt.date(2008,12,26),dt.date(2009,1,2))
    assert valid.tolist()==[[True,False]] and qc['doy_rejected']==1
def test_05_window_identity():
    i=json.loads((META/'D3_items_2003.json').read_text())['features'][0]
    assert window_key('D3',i,'sur_refl_b01',Window(0,0,10,10))!=window_key('D3',i,'sur_refl_b01',Window(1,0,10,10))
def test_06_invalid_qa_excluded():
    a=raw_evi();a['sur_refl_state_500m'][0,1]|=1;v,m,_=calc(a);result=aggregate(v,m,weights(),targets(),'evi');assert result.weight_sum.iloc[0]==1
def test_07_nodata_not_zero():
    a=raw_evi();a['sur_refl_b01'][0,0]=-28672;v,m,_=calc(a);assert np.isnan(v[0,0]) and not m[0,0]
def test_08_forest_group_area_geographic():
    grids=[grid_record(618,2979)];pieces,attrs=forest_pieces(grids,2000)
    assert set(x['forest_type'] for x in pieces)<= {'natural','planted'}
    assert sum(x['geometry'].area for x in pieces)==pytest.approx(attrs.total_mapped_forest_area.iloc[0])
    assert attrs.total_mapped_forest_area.iloc[0]+attrs.unknown_or_nodata_area.iloc[0]==pytest.approx(attrs.total_grid_area.iloc[0])
def test_09_weighted_moments():
    a=aggregate(np.array([1.,3.]),np.array([True,True]),weights(),targets(),'evi');assert a.weighted_sum.iloc[0]==10 and a.weighted_sum_of_squares.iloc[0]==28 and a.evi_weighted_mean.iloc[0]==2.5
def test_10_common_support():
    m=np.array([True,False])&np.array([True,True]);a=aggregate(np.array([1.,3.]),m,weights(),targets(),'evi');b=aggregate(np.array([2.,7.]),m,weights(),targets(),'gpp');assert a.weight_sum.iloc[0]==b.weight_sum.iloc[0]==1
def test_11_no_future_map():
    assert map_year(2003)==2000 and map_year(2010)==2005 and map_year(2020)==2015
def test_12_resume_failed_checkpoint(tmp_path):
    s=Store(tmp_path/'state.sqlite');sig=dict(dataset='D3',region='test',year=2003,source='id',window=[0,0,1,1],qa='v1');s.failure(sig,RuntimeError('temporary network failure'));assert not s.cached(sig)
    s.save(sig,pd.DataFrame(dict(grid_id=['g'],date=['2003-01-01'],forest_type=['natural'],value=[.2])),dict(source='real-fixture-marker-only'));assert s.cached(sig);assert not s.cached(sig|{'qa':'v2'})
def test_13_payload_source_mapping(tmp_path):
    s=Store(tmp_path/'state.sqlite');sig=dict(dataset='D3',region='test',year=2003);key=s.save(sig,pd.DataFrame({'value':[1.]}),{'source_item':'fixture'})
    r=s.db.execute('SELECT id,provenance,sha FROM jobs').fetchone();assert r[0]==key and json.loads(r[1])['source_item']=='fixture' and len(r[2])==64
def test_14_cleanup_protects_existing(tmp_path):
    cache=tmp_path/'cache';cache.mkdir();old=tmp_path/'old.tif';old.write_bytes(b'fixture');out=tmp_path/'out';out.write_bytes(b'checked')
    with pytest.raises(ValueError):cleanup_temporary(old,out,hash_file(out),cache)
    assert old.exists()
    temp=cache/'new.tif';temp.write_bytes(b'temporary')
    temp.with_suffix('.tif.temporary.json').write_text(json.dumps(dict(owner='stage1b_revised',reproducible_source=True,aggregation_verified=True)))
    cleanup_temporary(temp,out,hash_file(out),cache);assert not temp.exists() and old.exists()
def test_15_real_calendar_not_file_count():
    assert len(expected_dates('D2'))==14610 and len(expected_dates('D3'))==828
    result=check_calendar(pd.DataFrame(),'D3',['g']);assert not result.complete.any() and (result.missing_processing_time_steps==828).all()

def test_16_corrupt_partition_recovers_without_source_download(tmp_path,monkeypatch):
    import processing_store as module
    out=tmp_path/'processed';meta=tmp_path/'metadata';meta.mkdir();monkeypatch.setattr(module,'OUT',out);monkeypatch.setattr(module,'META',meta)
    s=Store(out/'quality_control/processing.sqlite');sig=dict(dataset='D3',region='test',year=2003)
    s.save(sig,pd.DataFrame(dict(grid_id=['g'],date=['2003-01-01'],forest_type=['natural'],value=[.25])),dict(source_item='isolated-fixture'))
    records=s.export();p=Path(records[0]['output_path']);original=hash_file(p);p.write_bytes(b'corrupt-test-fixture')
    assert s.cached(sig) and hash_file(p)==original
