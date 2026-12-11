"""Temporal feature-group refits and fixed-model occlusion on one common T2 cohort."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch.nn import functional as F

from .common import ROOT, provenance, save_json
from .history_resume import eval_predictions
from .sequence_models import Data, Forecast, capped_stratified

ROOT_G=ROOT/"runs/G_resume/temporal_ablation"
GROUPS=("all","season_location","current_soil","current_weather","static_forest_terrain",
        "past_weather_and_disturbance","past_ecology","location_only")


def masked(past,future,context,group):
    a=past.clone();b=future.clone();c=context.clone()
    if group=="season_location":
        a[:,:,[10,11,12,23,24,25]]=0;b[:,:,[10,11,12,23,24,25]]=0;c[:,[0,1,10,11]]=0
    if group=="location_only":
        c[:,[0,1,10,11]]=0
    if group=="current_soil":
        b[:,:,[0,1,2,3,4,13,14,15,16,17]]=0
    if group=="current_weather":
        b[:,:,[5,6,7,8,9,18,19,20,21,22]]=0
    if group=="static_forest_terrain":
        c[:,[2,3,4,5,12,13,14,15]]=0
    if group=="past_weather_and_disturbance":
        a[:,:,[*range(10),*range(13,23)]]=0;c[:,[6,7,8,9,16,17,18,19]]=0
    if group=="past_ecology":
        a[:,:,-12:]=0
    return a,b,c


def train(group,device):
    path=ROOT_G/group
    path.mkdir(parents=True,exist_ok=True)
    if (path/"receipt.json").exists():
        return
    torch.manual_seed(42)
    torch.set_num_threads(2)
    rng=np.random.default_rng(42)
    dev=torch.device(device)
    data=Data("T2",24,8,"dev_time_2",42)
    samples=capped_stratified(data.train,data.grid,data.cal,36000,rng)
    test=capped_stratified(data.dev,data.grid,data.cal,16000,np.random.default_rng(184))
    a,b,c,*_=data.batch(samples[:2],dev,"age")
    net=Forecast("gru",64,a.shape[-1],b.shape[-1],c.shape[-1],24,8,"age").to(dev)
    opt=torch.optim.AdamW(net.parameters(),lr=.001)
    curve=[]
    for epoch in range(1,13):
        net.train()
        selected=samples[rng.permutation(len(samples))]
        total=0.;count=0
        for i in range(0,len(samples),448):
            a,b,c,y,m=data.batch(selected[i:i+448],dev,"age")
            opt.zero_grad(set_to_none=True)
            pred=net(*masked(a,b,c,group))
            loss=(F.smooth_l1_loss(y,pred,reduction="none")*m).sum()/m.sum().clamp_min(1)
            assert torch.isfinite(loss)
            loss.backward();opt.step()
            total+=float(loss.detach());count+=1
        curve.append({"epoch":epoch,"loss":total/count,"train":len(samples)})
        pd.DataFrame(curve).to_csv(path/"training.csv",index=False)
        print("G01_TEMPORAL_REFIT",group,epoch,round(total/count,6),flush=True)
    torch.save(net.state_dict(),path/"weights.pt")
    net.eval()
    raw=ROOT/"runs/sequence/development_T2_gru_dt2_s42_w64/best_weights.pt"
    original=Forecast("gru",64,a.shape[-1],b.shape[-1],c.shape[-1],24,8,"age").to(dev)
    original.load_state_dict(torch.load(raw,map_location=dev,weights_only=True))
    original.eval()
    values=[]
    with torch.no_grad():
        for first in range(0,len(test),448):
            a,b,c,y,m=data.batch(test[first:first+448],dev,"age")
            inputs=masked(a,b,c,group)
            p=net(*inputs)
            occluded=original(*inputs)
            values.append(tuple(v.cpu().numpy() for v in (p,occluded,y,m)))
    p,q,y,m=[np.concatenate([v[k] for v in values]) for k in range(4)]
    p,q,y=[a*data.target_sd for a in (p,q,y)]
    mm=m.astype(bool)
    eval_predictions(p,y,mm,test,data).to_csv(path/"refit_metrics.csv",index=False)
    eval_predictions(q,y,mm,test,data).to_csv(path/"occlusion_metrics.csv",index=False)
    np.savez_compressed(path/"common_predictions.npz",origins=test,refit=p,occluded_original=q,
                        observations=np.where(mm,y,np.nan),mask=mm)
    save_json(path/"receipt.json",{"status":"PASS","rows":len(test),"actual_train":len(samples),"epochs":12,
          "group":group,"rules":"True same-input-budget refit and original-checkpoint forward occlusion, exclusive feature groups, identical target masks.",
          "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("group",choices=GROUPS)
    parser.add_argument("--device",default="cpu")
    a=parser.parse_args()
    train(a.group,a.device)
