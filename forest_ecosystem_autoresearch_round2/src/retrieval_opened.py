"""Exact batched fold-local historical retrieval on all common opened origins."""
import argparse
import fcntl
from collections import defaultdict
from pathlib import Path
import time

import joblib
import numpy as np
import pandas as pd
import torch

from .analog_retrieval import pack
from .common import EMBARGO, ROOT, provenance, read_json, save_json
from .common_transfer import LEADS, ROLES, TARGETS, add, concat_pair, scores
from .sequence_baselines import features
from .sequence_data import legal_target_windows
from .sequence_models import Data, capped_stratified, find_windows

OUT=ROOT/"runs/F09/actual_opened_retrieval"
MODELS=["seasonal","tree_reference",*[f"{m}_K{k}_{s}" for m in ("random","weather","weather_ecology")
                                  for k in (5,20) for s in ("analog","tree_residual")]]


def select_tree(task):
    path=ROOT/"runs/sequence_baselines"
    files=[path/f"{task}_{a}_dev_time_2_s42" for a in ("xgb3","xgb6")]
    metrics=[pd.read_csv(f/"metrics.csv").query('scope=="national" and weight=="equal_grid"').skill_vs_seasonal.mean() for f in files]
    winner=files[int(np.argmax(metrics))]
    return joblib.load(winner/"parameters.joblib")["estimators"],winner


def predict_tree(data,models,origins,history):
    chunks=[]
    for u in np.array_split(origins,max(1,int(np.ceil(len(origins)/4096)))):
        z,_,_=features(data,u,history_mode=history)
        z=z[:,[0,3,7]]
        q=z.reshape(-1,z.shape[-1])
        v=np.column_stack([a.predict(q) for a in models]).reshape(len(u),3,4)
        chunks.append(v)
    return np.concatenate(chunks)


def logical_neighbors(X,Y,device):
    memo=[]
    x=torch.as_tensor(X,device=device,dtype=torch.float32)
    x2=(x*x).sum(dim=1)
    for v in np.array_split(Y,max(1,int(np.ceil(len(Y)/1024)))):
        y=torch.as_tensor(v,device=device,dtype=torch.float32)
        distances=(y*y).sum(dim=1)[:,None]+x2[None,:]-2*y@x.T
        v,i=torch.topk(distances,20,largest=False,sorted=True)
        memo.append((i.cpu().numpy(),v.clamp(min=0).sqrt().cpu().numpy()))
    return tuple(np.concatenate([t[k] for t in memo]) for k in (0,1))


def aggregate(source,data,g):
    y=source["truth"]
    assert y.shape[1:]==(3,4)
    ids=source["origins"]
    for lead in range(3):
        a=concat_pair(y[:,lead])
        for k in range(6):
            ok=np.isfinite(a[:,k])
            if not ok.any():
                continue
            j=ids[ok,1]
            h=a[ok,k]
            for model in MODELS:
                p=concat_pair(source[model][:,lead])[ok,k]
                assert np.isfinite(p).all()
                add(g,p,h,np.ones(len(h)),j,k,lead,model)


def run(task,roles,device):
    torch.set_num_threads(4)
    device=torch.device(device)
    if device.type=="cuda":
        torch.cuda.set_per_process_memory_fraction(.19,device)
    data=Data(task,24,8,"dev_time_2",42)
    train=capped_stratified(data.train,data.grid,data.cal,80000,np.random.default_rng(42))
    models,ref=select_tree(task)
    wx,ex,targets=pack(data,train)
    targets=targets[:,[0,3,7]]
    scale=data.target_sd
    means=wx.mean(axis=0);std=np.maximum(wx.std(axis=0),.2)
    em=ex.mean(axis=0);es=np.maximum(ex.std(axis=0),.2)
    train_weather=(wx-means)/std
    train_eco=np.column_stack((train_weather,(ex-em)/es))
    train_base=predict_tree(data,models,train,"age")
    starts=train[:,0]%46
    ended=data.cal[train[:,0]+7,1:3].max(axis=1)
    for role in roles:
        dest=OUT/task/role
        dest.mkdir(parents=True,exist_ok=True)
        if (dest/"receipt.json").exists():
            continue
        start=time.monotonic()
        y0,y1,space,calibration=ROLES[role]
        times=legal_target_windows(data.cal,task,8)
        sites=np.flatnonzero(data.grid.space_reserved.eq(space).to_numpy())
        times=times[np.isin(data.cal[times,3],range(y0,y1+1))]
        assert not set(data.cal[times,3])&EMBARGO
        ids=find_windows(data.y,data.cal,sites,times,8,data.season)
        hist="age" if calibration else "none"
        residual=targets-train_base if calibration else targets-predict_tree(data,models,train,"none")
        report={m:np.zeros((3,6,11,len(data.grid))) for m in MODELS}
        yearly_cov=[]
        for year in range(y0,y1+1):
            select=ids[data.cal[ids[:,0],3]==year]
            f=dest/f"year_{year}.npz"
            if f.exists():
                with np.load(f,allow_pickle=False) as v:
                    source={k:v[k] for k in v.files}
                np.testing.assert_array_equal(source["origins"],select)
                aggregate(source,data,report)
                yearly_cov.append([year,*source["donor_coverage_counts"].tolist()])
                continue
            pieces=defaultdict(list)
            counts=np.zeros((3,2,3,4),np.int64)
            for t in np.unique(select[:,0]):
                q=select[select[:,0]==t]
                a,e,y=pack(data,q,history_mode=hist)
                y=y[:,[0,3,7]]
                base=predict_tree(data,models,q,hist)
                weather=(a-means)/std
                ecology=np.column_stack((weather,(e-em)/es))
                bins=np.abs(starts-(t%46))
                domain=np.flatnonzero((np.minimum(bins,46-bins)<=2)&(ended<=data.cal[t,0]))
                for i,name in enumerate(("random","weather","weather_ecology")):
                    if len(domain)<20:
                        lookup=np.zeros((len(q),20),dtype=int)
                        dist=np.full(lookup.shape,np.inf,dtype=np.float32)
                    elif name=="random":
                        rng=np.random.default_rng(2208+t)
                        order=rng.permutation(domain)
                        first=rng.integers(len(order),size=len(q))
                        lookup=order[(first[:,None]+np.arange(20))%len(order)]
                        dist=np.zeros(lookup.shape,dtype=np.float32)
                    else:
                        X=train_eco if name=="weather_ecology" and calibration else train_weather
                        Q=ecology if name=="weather_ecology" and calibration else weather
                        ind,dist=logical_neighbors(X[domain],Q,device)
                        lookup=domain[ind]
                    if len(domain)>=20:
                        assert (ended[lookup]<=data.cal[t,0]).all()
                    for ki,k in enumerate((5,20)):
                        l=lookup[:,:k]
                        w=np.where(np.isfinite(dist[:,:k]),1/(1+dist[:,:k]),0)[:,:,None,None]
                        obs=targets[l]
                        r=residual[l]
                        valid=np.isfinite(obs)
                        den=(w*valid).sum(axis=1)
                        estimate=(w*np.where(valid,obs,0)).sum(axis=1)
                        resid=(w*np.where(valid,r,0)).sum(axis=1)
                        estimate=np.divide(estimate,den,out=np.zeros_like(den),where=den>0)
                        resid=np.divide(resid,den,out=np.zeros_like(den),where=den>0)
                        counts[i,ki]+=(np.isfinite(y)&(den>0)).sum(axis=0)
                        pieces[f"{name}_K{k}_analog"].append(np.where(np.isfinite(y),estimate*scale,np.nan))
                        pieces[f"{name}_K{k}_tree_residual"].append(np.where(np.isfinite(y),(base+resid)*scale,np.nan))
                    pieces["donor_"+name].append(lookup.astype(np.int32))
                pieces["truth"].append(y*scale)
                pieces["origins"].append(q)
                pieces["seasonal"].append(np.where(np.isfinite(y),0.,np.nan))
                pieces["tree_reference"].append(np.where(np.isfinite(y),base*scale,np.nan))
            source={k:np.concatenate(v) for k,v in pieces.items()}
            np.testing.assert_array_equal(source["origins"],select)
            source["donor_coverage_counts"]=counts
            tmp=f.with_name(f".{f.name}.tmp.npz")
            np.savez_compressed(tmp,**source);tmp.replace(f)
            aggregate(source,data,report)
            yearly_cov.append([year,*counts.ravel().tolist()])
            print("F09_FULL_OPENED_YEAR",task,role,year,len(select),flush=True)
        scores(report,data.grid,task,role,"equal_grid").to_csv(dest/"metrics.csv",index=False)
        np.save(dest/"donor_origins.npy",train,allow_pickle=False)
        np.savez_compressed(dest/"donor_coverage.npz",years=np.arange(y0,y1+1),coverage=
                           np.stack([np.asarray(x[1:],dtype=np.int64).reshape(3,2,3,4) for x in yearly_cov]))
        save_json(dest/"receipt.json",{"status":"PASS","rows":len(ids),"donors":len(train),"role":role,"task":task,
            "device":str(device),"reference_model":str(ref.relative_to(ROOT)),"support":"All eligible common forecast origins. Past-only donor endpoints exactly checked.",
            "random_baseline":"Same-season distinct randomly ordered donors, without replacement within each query.",
            "history_calibration":calibration,"seconds":time.monotonic()-start,"provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--task",choices=["T2","T3"],required=True)
    p.add_argument("--roles",nargs="+",choices=list(ROLES),default=list(ROLES))
    p.add_argument("--device",default="cpu")
    a=p.parse_args()
    base=OUT/a.task
    base.mkdir(parents=True,exist_ok=True)
    with (base/".evaluation.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("F09_TASK_ALREADY_RUNNING",a.task,flush=True)
        else:
            run(a.task,a.roles,a.device)


