import numpy as np
import pytest
from ecofm.evaluation import scalar_metrics
from ecofm.analysis import cluster_bootstrap,smd,bh_fdr

def test_mask_and_constant_r2():
    m=scalar_metrics([1,1,999],[1,2,-999],[True,True,False])
    assert m['mae']==.5 and np.isnan(m['r2']) and m['n_values']==2

def test_coverage_denominator():
    m=scalar_metrics([1,2],[1,np.nan],[True,True]); assert m['coverage']==.5

def test_group_bootstrap_exact_difference():
    b=cluster_bootstrap([2,2,2,2],['a','a','b','b'],50)
    assert b['estimate']==b['lower']==b['upper']==2 and not b['reliable']

def test_balance_and_fdr():
    assert smd([1,2,3],[1,2,3])==0
    assert np.allclose(bh_fdr([.01,.02,.2]),[.03,.03,.2])
