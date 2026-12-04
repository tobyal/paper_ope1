from copy import deepcopy
import numpy as np
import pytest
from ecofm.retrieval import safe_reason,Donor,fuse,EcoRAG,key_groups
from ecofm.windows import ModelTarget

def test_safe_filters(make_input):
    q=make_input(); d=make_input('d','2010-05-09','dg','train')
    assert safe_reason(q,d)==''
    d.meta['split']='test'; assert safe_reason(q,d)=='fold_or_not_train'
    d.meta['split']='train'; d.meta['group_id']=q.meta['group_id']; assert safe_reason(q,d)=='same_event_group'
    d.meta['group_id']='dg'; d.meta['response_end']=q.origin; assert safe_reason(q,d)=='future_or_overlap'

def test_lambda_zero_and_mask_fallback(make_input):
    x=make_input(); fm=np.arange(12,dtype=float)
    assert np.array_equal(fuse(x.baseline,fm,[],[],0)[0],fm)
    donors=[Donor(x,np.ones(12)*-.2,np.ones(12,bool)) for _ in range(3)]
    pred,mask=fuse(x.baseline,fm,donors,[1/3]*3,1)
    assert np.allclose(pred,.32) and mask.all()
    donors[0].mask[0]=False
    pred,mask=fuse(x.baseline,fm,donors,[1/3]*3,.5)
    assert pred[0]==fm[0] and not mask[0]

def test_train_only_library(make_input,cfg):
    x=make_input()
    with pytest.raises(ValueError): EcoRAG(cfg).fit([x],[ModelTarget('q',np.ones((12,1)),np.ones((12,1),bool))])

def test_keys_have_no_response(make_input):
    x=make_input(); before=key_groups(x)
    x.meta['future_evi']=np.arange(12); x.meta['recovery_label']='leak'
    after=key_groups(x)
    for k in before: np.testing.assert_equal(before[k],after[k])

def test_censored_event_cannot_be_donor(make_input,cfg):
    x=make_input('d','2010-05-09','dg','train'); x.meta['event_censored']=True
    y=ModelTarget('d',np.ones((12,1))*.3,np.ones((12,1),bool))
    rag=EcoRAG(cfg).fit([x],[y]); assert len(rag.donors)==0
