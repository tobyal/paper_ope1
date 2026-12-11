"""Real, offline evaluation of the installed official Moirai checkpoint."""
from pathlib import Path
import importlib.metadata

import numpy as np
import pandas as pd
import torch

from .common import CFG, ROOT, provenance, save_json, sha
from .sequence_data import historical_eco
from .sequence_models import Data, capped_stratified

DEST=ROOT/"runs/F09/Moirai_legal_interface_and_real_inference"
WEIGHTS=Path(CFG["sources"]["round1"]).parent/"paper_ope1/weights/moirai-1.1-R-small"


def main():
    from uni2ts.model.moirai import MoiraiForecast,MoiraiModule
    DEST.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(2)
    torch.manual_seed(42)
    data=Data("T2",24,8,"dev_time_2",42)
    idx=capped_stratified(data.dev,data.grid,data.cal,1024,np.random.default_rng(8192))
    module=MoiraiModule.from_pretrained(str(WEIGHTS),local_files_only=True)
    patch=min(module.patch_sizes)
    model=MoiraiForecast(prediction_length=8,target_dim=4,feat_dynamic_real_dim=data.x.shape[-1]+data.context.shape[-1],
                         past_feat_dynamic_real_dim=0,context_length=24,module=module,patch_size=patch,num_samples=32)
    model.eval()
    assert model.past_length==24
    all_est=[];observations=[];baselines=[];pers=[];rejected=[]
    with torch.no_grad():
        for batch in np.array_split(idx,int(np.ceil(len(idx)/16))):
            t,g=batch.T
            history_p=data.lags
            offset=t[:,None]+np.arange(-24,8)
            target=t[:,None]+np.arange(8)
            pt,mask,_=historical_eco(data.y,data.cal,t,g,history_p)
            future=data.y[target,g[:,None]]
            season=data.season[target]
            wx=data.x[offset,g[:,None]]
            stat=np.broadcast_to(data.context[t//46,g][:,None,:],(len(batch),32,data.context.shape[-1]))
            cov=np.concatenate([(wx-data.mx)/data.sx,(stat-data.ms)/data.ss],axis=-1)
            known=np.isfinite(cov)
            prior_base=data.season[t[:,None]-history_p]
            mask_persist=mask&np.isfinite(prior_base)
            sel=np.where(mask_persist,np.arange(24)[None,:,None],-1).max(axis=1)
            latest=np.take_along_axis(pt-prior_base,np.maximum(sel,0)[:,None,:],axis=1)[:,0]
            persist=season+np.where(sel>=0,latest,0)[:,None,:]
            x=torch.as_tensor(np.where(mask,pt,0),dtype=torch.float32)
            k=torch.as_tensor(mask,dtype=torch.bool)
            p=torch.as_tensor(np.where(known,cov,0),dtype=torch.float32)
            out=model(past_target=x,past_observed_target=k,past_is_pad=torch.zeros(x.shape[:2],dtype=torch.bool),
                      feat_dynamic_real=p,observed_feat_dynamic_real=torch.as_tensor(known,dtype=torch.bool))
            v=out.median(dim=1).values.cpu().numpy()
            assert v.shape==future.shape
            low=np.array([-1,0,-1,0],dtype=np.float32); high=np.array([1,np.inf,1,np.inf],dtype=np.float32)
            v=np.clip(v,low,high)
            safe=np.isfinite(v)&mask.any(axis=1)[:,None,:]
            all_est.append(np.where(safe,v,season))
            observations.append(future);baselines.append(season);pers.append(persist);rejected.append(~safe)
    p,y,s,h,z=map(np.concatenate,(all_est,observations,baselines,pers,rejected))
    np.savez_compressed(DEST/"predictions.npz",moirai=p,seasonal=s,persistence=h,actual=y,
                        moirai_fallback=z,calendar_grid_indices=idx)
    rows=[]
    mask=np.isfinite(y)&np.isfinite(p)&np.isfinite(s)&np.isfinite(h)
    for period in (1,4,8):
        for j,label in enumerate(("EVI_NF","GPP_NF","EVI_PF","GPP_PF")):
            m=mask[:,period-1,j]
            obs=y[m,period-1,j]
            for name,values in (("moirai",p),("seasonal",s),("persistence",h)):
                err=values[m,period-1,j]-obs
                rows.append({"family":name,"target":label,"lead":period,"target_rows":len(obs),
                      "mae":np.abs(err).mean(),"rmse":np.sqrt(np.square(err).mean()),"bias":err.mean(),
                      "moirai_natural_coverage":1-z[m,period-1,j].mean()})
    pd.DataFrame(rows).to_csv(DEST/"metrics.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":int(mask.sum()),"query_windows":len(idx),
        "protocol_scope":"Real official checkpoint, one T2 development subdomain; no claim of nationwide or confirmed fitness.",
        "torch":torch.__version__,"uni2ts":importlib.metadata.version("uni2ts"),
        "weights_revision":(WEIGHTS/"revision.txt").read_text().strip(),
        "weights_sha256":sha(WEIGHTS/"model.safetensors"),"static_context":"Repeated known channels with observed mask",
        "input_support":"Past observed ecology mask, legal T2 weather, frozen prior forest context, and known calendar.",
        "prior_training_overlap":"Unknown; model is evaluated as pretrained diagnostic.",
        "embargoed_targets_read":False,"provenance":provenance([Path(__file__)])})
    print("F09_MOIRAI_ACTUAL",len(idx),len(rows),flush=True)


if __name__=="__main__":
    main()

