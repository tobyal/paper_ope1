"""Legal forecast-origin water history, ecological lag support, and paired deep ablations."""
import argparse
from pathlib import Path
import copy
import fcntl
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.preprocessing import SplineTransformer, StandardScaler
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
import torch
from torch import nn
from torch.nn import functional as F

from .common import EMBARGO, ROOT, provenance, read_json, save_json
from .hydro import END, START, V1, WIDTH
from .sequence_data import PACK
from .sequence_models import Data, Forecast, capped_stratified

OUT=ROOT/"runs/E02_F08_history"
HISTORY=ROOT/"data_derived/history_days_v1"
DAYS=(30,90,180,365)
SAMPLES=120000
VAL=20000
POLICIES=("current","short_water","long_water","ecology","disturbance","shuffle")
CANDIDATES=("all_joint","metric_separated","forest_separated","pair_consistency")


def exposure_cache():
    HISTORY.mkdir(parents=True,exist_ok=True)
    dest=HISTORY/"deficit_pp_days.npy"
    if dest.exists() and (HISTORY/"receipt.json").exists():
        return
    rank=np.load(V1/"ranks/rootzone_1981_2002.npy",mmap_mode="r")
    rank=rank.reshape(rank.shape[0],-1)
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    at=cal[:,0].astype(np.int64)
    origins=np.column_stack([at,*[at-span for span in DAYS]])
    idx=np.searchsorted(START,origins,side="right")-1
    assert (idx>=0).all() and (origins<=END[idx]).all()
    tmp=dest.with_name("deficit_pp_days.tmp.npy")
    data=np.lib.format.open_memmap(tmp,mode="w+",dtype=np.float32,shape=(len(at),len(rank),len(DAYS)))
    sums=np.zeros(len(DAYS),np.int64)
    for start in range(0,len(rank),1024):
        z=rank[start:start+1024]
        isfinite=np.isfinite(z)
        deficiency=np.where(isfinite,np.maximum(0,20-z),0)
        cs=np.column_stack([np.zeros(len(z)),np.cumsum(deficiency*WIDTH,axis=1)])
        n=np.column_stack([np.zeros(len(z)),np.cumsum(isfinite*WIDTH,axis=1)])
        frac=origins-START[idx]
        linear=cs[:,idx]+deficiency[:,idx]*frac
        days=n[:,idx]+isfinite[:,idx]*frac
        valid=(days[:,:,:1]-days[:,:,1:])==np.asarray(DAYS)
        x=np.where(valid,linear[:,:,:1]-linear[:,:,1:],np.nan)
        data[:,start:start+len(z)]=np.transpose(x,(1,0,2))
        sums+=valid.sum(axis=(0,1))
    data.flush()
    del data
    tmp.replace(dest)
    save_json(HISTORY/"receipt.json",{"status":"PASS","days":list(DAYS),"supported":sums.tolist(),
                    "lag_end_is_forecast_issue":True,"measurement":"Root-zone deficit below historical P20 integrated over actual whole/partial pentad days; every day of exposure must be supported.",
                    "provenance":provenance([Path(__file__)])})
    print("E02_PRERELEASE_WATER",sums.tolist(),flush=True)


def samples(data):
    train=capped_stratified(data.train,data.grid,data.cal,SAMPLES,np.random.default_rng(42))
    test=capped_stratified(data.dev,data.grid,data.cal,VAL,np.random.default_rng(8192))
    assert not set(data.cal[test[:,0],3])&EMBARGO
    return train,test


class HistoryData:
    def __init__(self,task,seed,policy,history,ecolength):
        self.data=Data(task,history,8,"dev_time_2",seed)
        self.water=np.load(HISTORY/"deficit_pp_days.npy",mmap_mode="r")
        self.policy=policy
        self.ecolength=ecolength
        train,_=samples(self.data)
        x=self.water[train[:,0],train[:,1]]
        self.center=np.nanmedian(x,axis=0)
        self.sd=np.maximum(np.nanstd(x,axis=0),1)
        self.target_sd=self.data.target_sd
        self.history=history

    def batch(self,ids,device):
        p=self.policy
        a,b,c,y,m=self.data.batch(ids,torch.device("cpu"),"age")
        a,b,c,y,m=[x.numpy().copy() for x in (a,b,c,y,m)]
        time,site=ids.T
        wx=a.shape[2]-12
        t0=self.water[time,site]
        value=(t0-self.center)/self.sd
        h=np.column_stack([np.where(np.isfinite(value),value,0),np.isfinite(value).astype(np.float32)]).astype(np.float32)
        if p=="current":
            a[:,:-1,:wx]=0
            h[:]=0
        if p=="short_water":
            h[:,[2,3,6,7]]=0
            a[:,:-4,:wx]=0
        if p in ("current","short_water","long_water"):
            a[:,:,-12:]=0
        if p not in ("disturbance","shuffle"):
            c[:,6:10]=0;c[:,16:20]=0
        if self.ecolength<self.history:
            a[:,:-self.ecolength,-12:]=0
        if p=="shuffle":
            # Permute past multivariate rows *within* origin. Every donor row
            # remains known when the target is issued. Keep newest row fixed.
            offsets=np.arange(self.history-1,dtype=np.uint64)
            keys=np.uint64(155921)*time.astype(np.uint64)+np.uint64(76831)*site.astype(np.uint64)
            z=keys[:,None]+np.uint64(0x9e3779b97f4a7c15)*(offsets+1)
            z=(z^(z>>30))*np.uint64(0xbf58476d1ce4e5b9)
            z=(z^(z>>27))*np.uint64(0x94d049bb133111eb)
            order=np.column_stack([np.argsort(z^(z>>31),axis=1),np.full(len(ids),self.history-1)])

            a=np.take_along_axis(a,order[:,:,None],axis=1)
        c=np.concatenate([c,h],axis=1)
        return [torch.as_tensor(np.ascontiguousarray(k),device=device,dtype=torch.float32) for k in (a,b,c,y,m)]


class OutputDesign(nn.Module):
    def __init__(self,mode,arch,width,shapes,h):
        super().__init__()
        self.mode=mode
        count=2 if mode in ("metric_separated","forest_separated") else 1
        self.models=nn.ModuleList([Forecast(arch,width,*shapes,h,8,"age") for _ in range(count)])

    def forward(self,past,future,context):
        a=self.models[0](past,future,context)
        if len(self.models)==1:
            return a
        b=self.models[1](past,future,context)
        if self.mode=="metric_separated":
            return torch.stack([a[...,0],b[...,1],a[...,2],b[...,3]],dim=-1)
        return torch.cat([a[...,:2],b[...,2:]],dim=-1)


def eval_predictions(p,y,mask,x,data):
    summary=[]
    for k in (0,3,7):
        for j,label in enumerate(("EVI_NF","GPP_NF","EVI_PF","GPP_PF","EVI_PF_minus_NF","GPP_PF_minus_NF")):
            p0=p[:,k];y0=y[:,k];m0=mask[:,k]
            if j<4:
                ok=m0[:,j];z=y0[ok,j];fit=p0[ok,j]
            else:
                l=j-4;r=j-2
                ok=m0[:,l]&m0[:,r];z=y0[ok,r]-y0[ok,l];fit=p0[ok,r]-p0[ok,l]
            if not ok.any():
                continue
            d=(fit-z)
            grid=x[ok,1]
            w=1/np.bincount(grid,minlength=len(data.grid))[grid]
            miss=np.abs(d)-np.abs(z)
            mu=np.average(miss,weights=w)
            blocks=data.grid.block_2.to_numpy()[grid]
            a=pd.Series(w*(miss-mu)).groupby(blocks).sum().to_numpy()
            se=np.sqrt(len(a)/(len(a)-1)*np.sum(a*a))/w.sum()
            summary.append({"lead":k+1,"metric":label,"rows":int(ok.sum()),"grids":len(np.unique(grid)),
                   "mae":np.average(np.abs(d),weights=w),"rmse":np.sqrt(np.average(d*d,weights=w)),
                   "r":np.corrcoef(z,fit)[0,1] if np.std(fit)>0 else np.nan,"bias":np.average(d,weights=w),
                   "paired_delta_zero":mu,"lower":mu-1.96*se,"upper":mu+1.96*se})
    return pd.DataFrame(summary)


def save_preds(path,data,test,est,obs,mask):
    np.savez_compressed(path/"predictions.npz",origins=test,prediction=est,observations=np.where(mask,obs,np.nan),mask=mask)
    eval_predictions(est,obs,mask,test,data).to_csv(path/"metrics.csv",index=False)


def packed_history(information, origins):
    chunks = [information.batch(origins[i:i+4096], torch.device("cpu"))
              for i in range(0, len(origins), 4096)]
    return tuple(torch.cat(parts, dim=0) for parts in zip(*chunks))


def train_neural(task,arch,mode,policy,history,ecolength,device):
    out=OUT/task/f"{arch}_{mode}_{policy}_h{history}_eco{ecolength}"
    out.mkdir(parents=True,exist_ok=True)
    with (out / ".fit.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("E02_NEURAL_ALREADY_RUNNING", out.name, flush=True)
        else:
            if not (out / "receipt.json").exists():
                fit_history(out,task,arch,mode,policy,history,ecolength,device)


def fit_history(out,task,arch,mode,policy,history,ecolength,device):
    exposure_cache()
    torch.manual_seed(42)
    torch.set_num_threads(2)
    rng=np.random.default_rng(42)
    device=torch.device(device)
    if device.type=="cuda":
        torch.cuda.set_per_process_memory_fraction(.08,device)
    information=HistoryData(task,42,policy,history,ecolength)
    data=information.data
    train,test=samples(data)
    training = packed_history(information, train)
    validation = packed_history(information, test)
    sample = np.random.default_rng(237).choice(len(train), 64, replace=False)
    for cached, expected in zip(training, information.batch(train[sample], torch.device("cpu"))):
        torch.testing.assert_close(cached[sample], expected, rtol=0, atol=0)
    shape=[z.shape[-1] for z in training[:3]]
    net=OutputDesign(mode,arch,64,shape,history).to(device)
    opt=torch.optim.AdamW(net.parameters(),lr=.001)
    def inference():
        net.eval()
        cache=[]
        for pos in range(0,len(test),512):
            u,v,s,y,m=(z[pos:pos+512].to(device) for z in validation)
            with torch.no_grad():
                prediction=net(u,v,s)
            cache.append((prediction.cpu().numpy()*data.target_sd,
                          y.cpu().numpy()*data.target_sd,m.cpu().numpy().astype(bool)))
        return [np.concatenate([q[k] for q in cache]) for k in range(3)]
    best=np.inf
    save=None
    records=[]
    start=time.monotonic()
    cap=24 if (task=="T2" and arch=="gru" and policy=="disturbance" and history==24 and ecolength==24) else 12
    for epoch in range(1,cap+1):
        net.train()
        scan=rng.permutation(len(train))
        total=0;n=0
        for i in range(0,len(scan),512):
            past,future,context,y,m=(z[scan[i:i+512]].to(device) for z in training)
            opt.zero_grad(set_to_none=True)
            p=net(past,future,context)
            loss=(F.smooth_l1_loss(p,y,reduction="none")*m).sum()/m.sum().clamp_min(1)
            if mode=="pair_consistency":
                physical_scale=torch.as_tensor(data.target_sd,device=device)
                physical_error=(p-y)*physical_scale
                paired=physical_error[:,:,2:]-physical_error[:,:,:2]
                pair_mask=m[:,:,2:]*m[:,:,:2]
                unit=torch.maximum(physical_scale[2:],physical_scale[:2])
                loss=loss+.25*(torch.abs(paired/unit)*pair_mask).sum()/pair_mask.sum().clamp_min(1)
            assert torch.isfinite(loss)
            loss.backward();nn.utils.clip_grad_norm_(net.parameters(),2.0);opt.step()
            total+=float(loss);n+=1
        obs,y,mask=inference()
        val=float(np.abs((obs-y)/data.target_sd)[mask].mean())
        records.append({"epoch":epoch,"train_loss":total/n,"scaled_validation_mae":val,"training_origins":len(train)})
        pd.DataFrame(records).to_csv(out/"training.csv",index=False)
        if val<best:
            best=val;save=copy.deepcopy(net.state_dict());best_epoch=epoch
        print("E02_F08_DEEP",task,arch,mode,policy,history,ecolength,epoch,round(val,6),flush=True)
        if epoch>=10 and epoch-best_epoch>=6:
            break
    net.load_state_dict(save)
    p,y,m=inference()
    save_preds(out,data,test,p,y,m)
    torch.save(net.state_dict(),out/"weights.pt")
    save_json(out/"receipt.json",{"status":"PASS","rows":len(test),"train_origins":len(train),
                    "eligible_training_origins":len(data.train),"architecture":arch,"design":mode,"policy":policy,
                    "history_length":history,"ecology_length":ecolength,"epochs":len(records),
                    "native_target_mask":True,"no_embargo_read":True,"elapsed_s":time.monotonic()-start,
                    "device":str(device),"cached_features_exact_check_rows":len(sample),
                    "provenance":provenance([Path(__file__)])})


def train_tabular(task):
    from xgboost import XGBRegressor
    exposure_cache()
    results=[]
    for policy in POLICIES:
        history=HistoryData(task,42,policy,46,46)
        data=history.data
        train,test=samples(data)
        def matrix(ids):
            result=[]
            for first in range(0,len(ids),2048):
                a,b,c,y,m=[t.numpy() for t in history.batch(ids[first:first+2048],torch.device("cpu"))]
                # Grouped, legal inputs comparable to the sequence learner.
                x=np.column_stack([a[:,-1],a[:,-4:].mean(axis=1),a[:,-12:].mean(axis=1),
                                  a[:,-24:].mean(axis=1),a.mean(axis=1),b[:,0],c])
                result.append((x,y[:,0],m[:,0].astype(bool)))
            return [np.concatenate([s[k] for s in result]) for k in range(3)]
        X,y,k=matrix(train);V,z,j=matrix(test)
        path=OUT/task/f"tabular_{policy}"
        path.mkdir(parents=True,exist_ok=True)
        for name in ("GAM","XGB"):
            receipt=path/(name+"_receipt.json")
            if receipt.exists():
                continue
            fitted=[];pred=[]
            for c in range(4):
                sel=k[:,c]
                model=(make_pipeline(SplineTransformer(n_knots=4,knots="uniform",include_bias=False),
                                      StandardScaler(),Ridge(alpha=20)) if name=="GAM" else
                       XGBRegressor(n_estimators=120,max_depth=4,learning_rate=.08,tree_method="hist",n_jobs=3,random_state=42))
                model.fit(X[sel],y[sel,c]);fitted.append(model)
                pred.append(model.predict(V)*data.target_sd[c])
            p=np.stack(pred,axis=1)
            y0=z*data.target_sd
            np.savez_compressed(path/f"{name}_predictions.npz",origins=test,mask=j,actual=np.where(j,y0,np.nan),
                                prediction=np.where(j,p,np.nan))
            out=[]
            for c in range(4):
                ok=j[:,c]
                err=p[ok,c]-y0[ok,c]
                out.append({"policy":policy,"model":name,"target":c,"supported":int(ok.sum()),
                            "mae":float(abs(err).mean()),"rmse":float(np.sqrt(np.square(err).mean()))})
            pd.DataFrame(out).to_csv(path/f"{name}_metrics.csv",index=False)
            joblib.dump(fitted,path/f"{name}.joblib",compress=3)
            save_json(receipt,{"status":"PASS","rows":len(test),"train_origins":len(train),"model":name,
                       "policy":policy,"provenance":provenance([Path(__file__)])})
            print("E02_TABULAR_HISTORY",task,name,policy,len(train),len(test),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["cache","deep","tabular"])
    p.add_argument("--task",choices=["T2","T3"],default="T2")
    p.add_argument("--arch",choices=["gru","tcn","patch"],default="gru")
    p.add_argument("--mode",choices=CANDIDATES,default="all_joint")
    p.add_argument("--policy",choices=POLICIES,default="disturbance")
    p.add_argument("--history",type=int,choices=[12,24,46],default=24)
    p.add_argument("--eco",type=int,choices=[4,12,24,46],default=24)
    p.add_argument("--device",default="cpu")
    a=p.parse_args()
    if a.command=="cache":
        exposure_cache()
    elif a.command=="tabular":
        train_tabular(a.task)
    else:
        train_neural(a.task,a.arch,a.mode,a.policy,a.history,a.eco,a.device)


