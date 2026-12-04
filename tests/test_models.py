from copy import deepcopy
import json
import numpy as np
import pytest
from ecofm.models import BiGRU,Moirai,Seasonal
from ecofm.windows import ModelTarget
from ecofm.config import ROOT

def test_seasonal_target_scale_and_missing(make_input):
    x=make_input(); x.baseline[0]=np.nan
    p=Seasonal().predict([x]); assert p.shape==(1,12) and np.isnan(p[0,0]) and p[0,1]==.4

def test_masked_supervision_and_scaler_train_only(make_input,cfg,tmp_path):
    cfg=deepcopy(cfg); cfg['run']['device']='cpu'; cfg['model']['bigru_max_epochs']=1
    xs=[make_input(str(i),f'{2005+i}-05-09',str(i),'train') for i in range(4)]
    ys=[ModelTarget(x.window_id,np.ones((12,1))*.4,np.array([[False]]+[[True]]*11)) for x in xs]
    val=[make_input('v','2014-05-09','v','val')]
    vy=[ModelTarget('v',np.ones((12,1))*.4,np.ones((12,1),bool))]
    a=BiGRU(cfg).fit(xs,ys,val,vy,tmp_path)
    changed=deepcopy(ys)
    for y in changed: y.future_evi[0,0]=9999
    b=BiGRU(cfg).fit(xs,changed,val,vy,tmp_path)
    np.testing.assert_array_equal(a.predict(val),b.predict(val))
    # The future *validation* condition must not enter train-fitted scaler statistics.
    for x in val: x.known_cov*=999
    assert a.scalers[0].n_samples_seen_==4*46
    before=a.scalers[0].mean_.copy(); a.predict(val)
    np.testing.assert_array_equal(before,a.scalers[0].mean_)

def test_real_moirai_checkpoint_masks_future_covariates(make_input,cfg,tmp_path):
    if not (ROOT/'weights/moirai-1.1-R-small/model.safetensors').exists(): pytest.skip('Official checkpoint unavailable; not a mock model pass')
    xs=[make_input(),make_input('q2')]; xs[0].past_target[0,0]=np.nan; xs[0].past_target_mask[0,0]=False
    model=Moirai(cfg,tmp_path); a=model.predict(xs)
    assert a.shape==(2,12) and np.isfinite(a).all()
    info=json.loads((tmp_path/'moirai_result.json').read_text())
    assert info['parameters']>13_000_000 and info['trainable_parameters']==0
    assert info['actual_input_shapes'][0]['feat_dynamic_real']==[2,58,14]
    assert info['future_covariate_response_mean_abs']>=0
    xs[0].meta.update(future_evi=[999]*12,future_qa=[False]*12)
    b=model.predict(xs); np.testing.assert_array_equal(a,b)
