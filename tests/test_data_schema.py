import numpy as np
import pandas as pd
import pytest
from ecofm.data import root_moisture,vpd,modis_qa,weighted_pixels,validate_table

def test_physics():
    assert root_moisture(.1,.2,.3)==pytest.approx(.265)
    assert np.isnan(root_moisture(.1,np.nan,.3))
    assert vpd(20,20)==0 and vpd(30,20)>0

def test_qa_bits_and_scaling_once():
    e,ok=modis_qa([5000,5000,5000,5000,-3000],[0]*5,[0,1<<10,1<<14,1<<15,0])
    assert ok.tolist()==[True,False,False,False,False] and e[0]==.5

def test_area_weighting():
    r=weighted_pixels([.2,.8],[100,300],[True,True],400)
    assert r['value']==pytest.approx(.65) and r['valid_pixels']==2
    assert np.isnan(weighted_pixels([.2,.8],[100,300],[True,False],400)['value'])

@pytest.mark.parametrize('df',[
 pd.DataFrame({'id':[1,1],'data_mode':['real','real']}),
 pd.DataFrame({'id':[1],'data_mode':['synthetic']}),
 pd.DataFrame({'id':[1],'data_mode':['real'],'forest_type':['guessed_1']}),
 pd.DataFrame({'id':[1],'data_mode':['real'],'evi':[5000]}),
])
def test_reject_schema(df):
    with pytest.raises(ValueError): validate_table(df,['id'],'real')
