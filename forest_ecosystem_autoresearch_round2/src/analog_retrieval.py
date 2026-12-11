"""Fold-local, time-valid historical analogs with random, weather and eco controls."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
import torch

from .common import ROOT, parquet_atomic, provenance, save_json
from .sequence_models import Data, capped_stratified

DEST=ROOT/"runs/F09/retrieval_development"
CONFIGS=(("random",5),("random",20),("weather",5),("weather",20),("weather_ecology",5),("weather_ecology",20))


def pack(data,ids,history_mode="age"):
    m=[];h=[];y=[];mask=[]
    for batch in np.array_split(ids,max(1,len(ids)//4096)):
        hist,future,stat,target,valid=[t.numpy() for t in data.batch(batch,torch.device("cpu"),history_mode)]
        weather=hist[:,:,:26]
        x=np.column_stack([weather[:,-1,:13],weather[:,-4:,:13].mean(axis=1),weather[:,-12:,:13].mean(axis=1),
                           weather.mean(axis=1),stat,future[:,0,:13],future[:,:,:13].mean(axis=1)])
        eco=hist[:,:,26:]
        z=np.column_stack([eco[:,-1],eco[:,-4:].mean(axis=1),eco[:,-12:].mean(axis=1),eco.mean(axis=1)])
        m.append(x);h.append(z)
        y.append(np.where(valid,target,np.nan))
    return np.concatenate(m),np.concatenate(h),np.concatenate(y)


def predict(donor,inds,distance):
    pair=donor[inds]
    good=np.isfinite(pair)
    w=np.divide(1,1+distance).astype(np.float32)[...,None,None]
    sumw=(w*good).sum(axis=1)
    values=np.where(good,pair,0)
    estimate=np.divide((w*values).sum(axis=1),sumw,out=np.zeros_like(sumw),where=sumw>0)
    return estimate,(sumw>0)


def fit(task,fold,train_cap,val_cap,seed):
    data=Data(task,24,8,fold,seed)
    root=DEST/f"{task}_{fold}_s{seed}"
    root.mkdir(parents=True,exist_ok=True)
    if (root/"receipt.json").exists():
        return
    rng=np.random.default_rng(seed)
    tr=capped_stratified(data.train,data.grid,data.cal,train_cap,rng)
    ve=capped_stratified(data.dev,data.grid,data.cal,val_cap,np.random.default_rng(8192))
    wx,ex,target=pack(data,tr);wv,ev,truth=pack(data,ve)
    means=[];scales=[]
    normalized=[]
    for first,second in ((wx,wv),(ex,ev)):
        mu=first.mean(axis=0);sv=np.maximum(first.std(axis=0),.2)
        means.append(mu);scales.append(sv)
        normalized.append(((first-mu)/sv,(second-mu)/sv))
    train_ended=np.maximum(data.cal[tr[:,0]+7,1],data.cal[tr[:,0]+7,2])
    val_issue=data.cal[ve[:,0],0]
    starts=tr[:,0]%46
    val_starts=ve[:,0]%46
    records=[]
    for method,k in CONFIGS:
        result=np.zeros_like(truth)
        available=np.zeros(truth.shape,dtype=bool)
        selected=np.zeros((len(ve),k),dtype=np.int32)-1
        dist=np.full((len(ve),k),np.nan,dtype=np.float32)
        for vtime in np.unique(ve[:,0]):
            g=np.flatnonzero(ve[:,0]==vtime)
            slot=int(vtime%46)
            delta=np.abs(starts-slot)
            close=(np.minimum(delta,46-delta)<=2)
            # The retrospective T2 donor set uses preceding observed years.
            # T3 additionally requires the donor's final target support to end by issue.
            eligible=close&(train_ended<=data.cal[vtime,0])
            pool=np.flatnonzero(eligible)
            if len(pool)<k:
                continue
            if method=="random":
                sub=np.stack([rng.choice(pool,k,replace=False) for _ in g])
                distance=np.zeros(sub.shape)
            else:
                a,b=normalized[0]
                if method=="weather_ecology":
                    a=np.column_stack([a,normalized[1][0]])
                    b=np.column_stack([b,normalized[1][1]])
                tree=cKDTree(a[pool])
                distance,neighbors=tree.query(b[g],k=k,workers=2)
                sub=pool[neighbors]
            assert (train_ended[sub]<=val_issue[g,None]).all()
            value,via=predict(target,sub,distance)
            result[g]=value;available[g]=via;selected[g]=sub;dist[g]=distance
        truth_units=truth*data.target_sd
        pred=result*data.target_sd
        pred_file=root/f"{method}_K{k}.npz"
        np.savez_compressed(pred_file,target=truth_units,prediction=pred,via_donor=available,
                            query_pairs=ve,donor_pairs=tr,neighbors=selected,distances=dist)
        for h in (0,3,7):
            for index,name in enumerate(("EVI_NF","GPP_NF","EVI_PF","GPP_PF")):
                v=np.isfinite(truth[:,h,index])
                yp=pred[v,h,index];yt=truth_units[v,h,index]
                delta=np.abs(yp-yt)-np.abs(yt)
                b=data.grid.block_2.to_numpy()[ve[v,1]]
                z=pd.Series(delta-delta.mean()).groupby(b).sum().to_numpy()
                n=len(z);se=np.sqrt(np.square(z).sum()*n/(n-1))/len(delta) if n>1 else np.nan
                records.append({"method":method,"k":k,"lead":h+1,"target":name,"rows":len(yt),"blocks":n,
                   "donor_coverage":available[v,h,index].mean(),"mae":np.abs(yp-yt).mean(),
                   "rmse":np.sqrt(np.square(yp-yt).mean()),"bias":np.mean(yp-yt),
                   "delta_vs_zero":delta.mean(),"delta_lower":delta.mean()-1.96*se,
                   "delta_upper":delta.mean()+1.96*se})
        print("F09_RETRIEVAL",task,fold,method,k,int((selected[:,0]>=0).sum()),flush=True)
    pd.DataFrame(records).to_csv(root/"metrics.csv",index=False)
    np.savez_compressed(root/"normalization.npz",weather_means=means[0],weather_scales=scales[0],
                        eco_means=means[1],eco_scales=scales[1])
    save_json(root/"receipt.json",{"status":"PASS","rows":len(records),"task":task,"fold":fold,"seed":seed,
        "retrieval_library_windows":len(tr),"evaluated_origins":len(ve),"evaluation_is_subsampled":len(ve)<len(data.dev),
        "method":"Common ±2 nominal season slots, legal donor labels end by query issue. No waveform from future targets or QA is input.",
        "strategy":"Random, weather neighbors, weather plus valid historical ecology, K=5 and K=20. Seasonal zero fallback is used when donors cannot supply a component.",
        "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--task",choices=("T2","T3"),required=True)
    parser.add_argument("--fold",default="dev_time_2")
    parser.add_argument("--train-cap",type=int,default=100000)
    parser.add_argument("--val-cap",type=int,default=24000)
    parser.add_argument("--seed",type=int,default=42)
    a=parser.parse_args()
    torch.set_num_threads(2)
    fit(a.task,a.fold,a.train_cap,a.val_cap,a.seed)

