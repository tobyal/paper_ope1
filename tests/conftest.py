import numpy as np
import pandas as pd
import pytest
from ecofm.config import load,ROOT
from ecofm.windows import ModelInput,ModelTarget

@pytest.fixture
def cfg(): return load(ROOT/'configs/smoke.yaml')

@pytest.fixture
def make_input():
    def make(name='q',origin='2016-05-09',group='qgroup',split='test',grid='g',kind='PF'):
        L,H=46,12; start=pd.Timestamp(origin)
        dates=pd.date_range(start-pd.Timedelta(days=L*16),periods=L+H,freq='16D').tolist()
        known=np.tile([40,20,1,.3,.25,50,30,5,.4,.9,16],(L+H,1)).astype(float)
        hist={k:v for k,v in zip(['anomaly_3m','anomaly_6m','pre_mm_sum_3m','vpd_kpa_mean_3m','sm_pct_mean_3m','prior_drought'],[.1,.05,40,1,50,2])}
        meta={'grid_id':grid,'forest_type':kind,'block_id':'b','climate_stratum':'c','season_slot':9,'response_end':start+pd.Timedelta(days=H*16),'baseline_id':'b0','growing':[True]*H,'ends':[d+pd.Timedelta(days=16) for d in dates[-H:]],'slot_days':[16]*H,'history':hist,'event_id':name+'event','group_id':group,'event_start':start,'water_end':start+pd.Timedelta(days=32),'fd_sd':'FD','rate':5.,'min_percentile':10.,'duration_days':40.,'severity':200.,'data_mode':'synthetic','split':split,'fold':'T','pentad_profile':[55,39,18,10,12,15,22]}
        return ModelInput(name,name,start,np.ones((L,1))*.4,np.ones((L,1),bool),np.ones((L,1))*.5,np.ones((L,1),bool),known,np.ones_like(known,bool),np.array([kind=='PF',200,8.],float),np.ones(3,bool),dates,np.ones(H)*.4,meta)
    return make
