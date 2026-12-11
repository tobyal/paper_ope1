"""T1 MLP baseline on audited R04 GPP events."""
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from .common import ROOT, parquet_atomic, provenance, save_json
from .event_models import ALL, ARMS, folds, grid_weight, opened_cohort, score

DEST=ROOT/"runs/F03/T1_GPP_R04_MLP"


def train(tr,validation,width,seed,epochs=None):
    torch.manual_seed(seed)
    rng=np.random.default_rng(seed)
    x=tr[ALL].to_numpy(dtype=np.float32)
    avg=x.mean(axis=0);sd=np.maximum(x.std(axis=0),1e-5)
    y=tr.effect.to_numpy(dtype=np.float32)
    y_mean=y.mean();y_sd=y.std()
    z=(x-avg)/sd;r=(y-y_mean)/y_sd
    model=nn.Sequential(nn.Linear(z.shape[1],width),nn.GELU(),nn.Dropout(.1),
             nn.Linear(width,width//2),nn.GELU(),nn.Linear(width//2,1))
    opt=torch.optim.AdamW(model.parameters(),lr=.001)
    def pred(frame):
        model.eval()
        with torch.no_grad():
            return (model(torch.tensor((frame[ALL].to_numpy(dtype=np.float32)-avg)/sd)).numpy()[:,0]*y_sd+y_mean)
    def loss(predicted,actual,w):
        return (nn.functional.smooth_l1_loss(predicted,actual,reduction="none")*w).mean()
    weight=grid_weight(tr).astype(np.float32)
    weight/=weight.mean()
    curves=[];minimum=np.inf;best=None;best_epoch=0
    for epoch in range(1,(epochs or 40)+1):
        model.train()
        for batch in np.array_split(rng.permutation(len(z)),max(1,len(z)//256)):
            opt.zero_grad(set_to_none=True)
            p=model(torch.from_numpy(z[batch]))[:,0]
            err=loss(p,torch.from_numpy(r[batch]),torch.from_numpy(weight[batch]))
            assert torch.isfinite(err)
            err.backward();opt.step()
        if validation is None:
            continue
        p=pred(validation)
        val=float(np.average(np.abs(p-validation.effect),weights=grid_weight(validation)))
        curves.append({"epoch":epoch,"mae":val})
        if val<minimum:
            minimum=val;best_epoch=epoch
            best={k:v.detach().clone() for k,v in model.state_dict().items()}
        if epoch>=10 and epoch-best_epoch>=6:
            break
    if best is not None:
        model.load_state_dict(best)
    state={"state_dict":model.state_dict(),"x_mean":avg,"x_sd":sd,"y_mean":y_mean,"y_sd":y_sd,
           "width":width,"best_epoch":best_epoch if validation is not None else epochs}
    return pred,state,curves


def run():
    torch.set_num_threads(2)
    DEST.mkdir(parents=True,exist_ok=True)
    a=opened_cohort();tr=a[a.arm.eq("discovery")]
    stats=[];curves=[];settings=[]
    for width in (128,256):
        compare=[];epochs=[]
        for label,fit,te in folds(tr):
            pred,m,curve=train(fit,te,width,42)
            p=pred(te);s=score(te.effect.to_numpy(),p,grid_weight(te))
            curves.extend({"fold":label,"width":width,**q} for q in curve)
            compare.append(s["MAE"]);epochs.append(m["best_epoch"])
            torch.save(m,DEST/f"development_{label}_width{width}.pt")
            stats.append({"fold":label,"width":width,"n_train":len(fit),"n_test":len(te),**s})
        settings.append((np.mean(compare),width,max(10,int(np.median(epochs)))))
    _,chosen,epoch=min(settings)
    save_json(DEST/"frozen_development_choice.json",{"width":chosen,"epochs":epoch,"seed":42,
              "mean_mae_and_epochs_by_width":[[float(a),b,c] for a,b,c in settings]})
    predict,state,_=train(tr,None,chosen,42,epochs=epoch)
    torch.save(state,DEST/"transfer_weights.pt")
    outputs=[]
    for arm in ARMS:
        f=a[a.arm.eq(arm)]
        p=predict(f);s=score(f.effect.to_numpy(),p,grid_weight(f))
        stats.append({"fold":arm,"width":chosen,"n_train":len(tr),"n_test":len(f),**s})
        outputs.append(f[["hydro_event_id","grid_id","block_2","arm","effect"]].assign(prediction=p))
    pd.DataFrame(stats).to_csv(DEST/"metrics.csv",index=False)
    pd.DataFrame(curves).to_csv(DEST/"training_curves.csv",index=False)
    parquet_atomic(pd.concat(outputs,ignore_index=True),DEST/"transfer_predictions.parquet")
    save_json(DEST/"receipt.json",{"status":"PASS","rows":sum(len(x) for x in outputs),"train_events":len(tr),
         "scope":"Strict R04 GPP bridge, two settings and five development folds before opening existing transfers in this run.",
         "provenance":provenance([Path(__file__)])})
    print("F03_T1_R04_MLP_COMPLETE",len(tr),chosen,epoch,flush=True)


if __name__=="__main__":
    run()
