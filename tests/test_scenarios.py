from copy import deepcopy
import numpy as np
import pytest
from ecofm.scenarios import construct,interaction,ScenarioSupport,four_way
from ecofm.windows import input_hash

def test_cf0_identity(make_input):
    x=make_input(); y=construct(x)
    assert np.array_equal(x.known_cov,y.known_cov) and np.array_equal(x.baseline,y.baseline)

def test_joint_block_and_fixed_reference(make_input):
    a=make_input(); d=make_input('d','2010-05-09','dg','train')
    d.past_target*=1.2; d.known_cov[:46,0]*=.8
    x=construct(a,history=d)
    assert np.array_equal(x.past_target,d.past_target)
    assert np.array_equal(x.known_cov[:46,:8],d.known_cov[:46,:8])
    assert np.array_equal(x.known_cov[46:],a.known_cov[46:]) and np.array_equal(x.baseline,a.baseline)

def test_cross_grid_rejected(make_input):
    with pytest.raises(ValueError): construct(make_input(),climate=make_input('d',grid='different'))

def test_four_cells_required():
    assert interaction({'FH':8,'FN':3,'SH':4,'SN':2})==3
    assert np.isnan(interaction({'FH':8,'FN':3,'SH':4}))

def test_unsupported_jump(make_input):
    train=[make_input(str(i),f'{2004+i}-05-09',str(i),'train') for i in range(4)]
    support=ScenarioSupport().fit(train)
    anchor=make_input(); x=deepcopy(anchor); x.known_cov[46,1]=99
    ok,reason,_=support.validate(x,anchor)
    assert not ok and reason=='boundary_jump_99pct'

def test_cf1_joint_future_copy_and_reclassification(make_input):
    a=make_input(); d=make_input('d','2010-05-09','dg','train')
    d.known_cov[46:,0]*=.9
    x=construct(a,climate=d)
    np.testing.assert_array_equal(x.known_cov[46:,:8],d.known_cov[46:,:8])
    np.testing.assert_array_equal(x.past_target,a.past_target)
    assert x.meta['fd_sd']=='FD' and x.meta['water_end']==a.meta['water_end']

def test_cf4_positive_and_missing_cell(make_input):
    train=[make_input(str(i),f'{2004+i}-05-09',str(i),'train') for i in range(8)]
    for i,x in enumerate(train): x.static_cov[1]+=i
    support=ScenarioSupport().fit(train)
    a=make_input(); fast=deepcopy(a); slow=deepcopy(a)
    slow.meta['fd_sd']='SD'; slow.meta['pentad_profile']=[50,39,37,35,32,29,26,23,19,17,15,16,22]
    out,reason=four_way(a,fast,slow,a,a,support)
    assert set(out)=={'FH','FN','SH','SN'} and not reason
    out,reason=four_way(a,fast,slow,a,None,support)
    assert out=={} and reason=='missing_four_way_cell'
