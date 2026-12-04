import pandas as pd
import pytest
from ecofm.windows import temporal_split,audit_splits,spatial_assignment

def test_boundaries():
    assert temporal_split(pd.Timestamp('2012-11-01'),pd.Timestamp('2013-03-01'))=='excluded'
    assert temporal_split(pd.Timestamp('2013-01-01'),pd.Timestamp('2013-06-01'))=='val'

def test_reject_cross_split_event():
    d=pd.DataFrame([{'reason':'selected','group_id':'same','grid_id':'g','origin':pd.Timestamp('2010-01-01'),'target_end':pd.Timestamp('2010-07-01'),'split':'train'},{'reason':'selected','group_id':'same','grid_id':'g','origin':pd.Timestamp('2016-01-01'),'target_end':pd.Timestamp('2016-07-01'),'split':'test'}])
    with pytest.raises(AssertionError): audit_splits(d)

def test_insufficient_spatial_support():
    s=pd.DataFrame({'block_id':['a','b']})
    assignment,report=spatial_assignment(s)
    assert not assignment and report['status']=='INSUFFICIENT_SUPPORT'

def test_spatial_buffer_to_block_boundary_and_grid_pairing():
    s=pd.DataFrame([{'grid_id':f'g{i}','block_id':f'b{i:02d}','lon':111+2*i,'lat':31.,'forest_type':kind} for i in range(12) for kind in ['PF','NF']])
    initial,_=spatial_assignment(s,seed=42,buffer_km=0)
    chosen=None
    for j in range(12):
        if initial[f'g{j}']!='test': continue
        for i in [j-1,j+1]:
            if 0<=i<12 and initial[f'g{i}']=='train':
                chosen=(i,j); break
        if chosen: break
    assert chosen is not None
    i,j=chosen
    s.loc[s.grid_id==f'g{i}','lon']=(110+2*j-.01) if i<j else (112+2*j+.01)
    assigned,report=spatial_assignment(s,seed=42,buffer_km=50)
    assert assigned[f'g{i}']=='excluded_buffer' and f'g{i}' in report['excluded_grids']
    assert len(assigned)==s.grid_id.nunique()
