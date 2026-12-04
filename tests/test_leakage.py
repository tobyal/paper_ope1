from copy import deepcopy
import numpy as np
import pytest
from ecofm.models import flat,Seasonal
from ecofm.retrieval import safe_reason,key_groups,EcoRAG
from ecofm.windows import ModelTarget

def test_future_fields_not_used_by_inputs_keys_or_prediction(make_input):
    x=make_input(); changed=deepcopy(x)
    changed.meta.update(future_evi=[999]*12,future_ndvi=[-999]*12,target_qa=[False]*12,recovery_date='9999-12-31')
    np.testing.assert_array_equal(flat(x),flat(changed))
    np.testing.assert_array_equal(Seasonal().predict([x]),Seasonal().predict([changed]))
    for g,values in key_groups(x).items(): np.testing.assert_array_equal(values,key_groups(changed)[g])

def test_heldout_block_and_buffer_donors_rejected(make_input):
    q=make_input(); d=make_input('d','2010-05-09','other','train')
    q.meta.update(fold='S',heldout_blocks=['b']); d.meta['fold']='S'
    assert safe_reason(q,d)=='heldout_block'
    q.meta['heldout_blocks']=[]; d.meta['buffer_excluded']=True
    assert safe_reason(q,d)=='spatial_buffer'

def test_response_mutation_keeps_retrieval_ids(make_input,cfg):
    xs=[]; ys=[]
    for i in range(8):
        x=make_input(f'd{i}',f'{2003+i}-05-09',f'group{i}','train')
        x.meta['history']['anomaly_3m']+=i*.0001
        x.known_cov[:,1]+=i*.001
        xs.append(x); ys.append(ModelTarget(x.window_id,np.ones((12,1))*.35,np.ones((12,1),bool)))
    rag=EcoRAG(cfg).fit(xs,ys); query=make_input()
    a,w,info=rag.retrieve_for_prediction(query)
    ids=[x.input.window_id for x in a]
    for d in rag.donors: d.anomaly[:]=np.arange(12)*100
    b,_,_=rag.retrieve_for_prediction(query)
    assert [x.input.window_id for x in b]==ids
    assert all(safe_reason(query,d.input)=='' for d in b)
