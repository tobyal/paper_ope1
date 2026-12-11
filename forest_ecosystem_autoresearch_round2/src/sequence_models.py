"""Actual CNN, recurrent, Transformer and mask-aware learners for T2/T3."""
import argparse
import copy
import json
import os
import random
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.nn import functional as F

from .common import CFG, ROOT, provenance, save_json
from .sequence_data import PACK, background_for_issue, historical_eco, legal_target_windows

ARCHITECTURES=("mlp","gru","lstm","bigru_attn","tcn","patch","grud")


class CausalBlock(nn.Module):
    def __init__(self,width,dilation):
        super().__init__()
        self.padding=2*dilation
        self.conv=nn.Conv1d(width,width,kernel_size=3,dilation=dilation)
        self.norm=nn.LayerNorm(width)
        self.dropout=nn.Dropout(.1)

    def forward(self,x):
        z=self.conv(F.pad(x,(self.padding,0)))
        return x+self.dropout(F.gelu(self.norm(z.transpose(1,2))).transpose(1,2))


class Forecast(nn.Module):
    def __init__(self,model,width,inputs,future,static,history,horizon,history_mode):
        super().__init__()
        self.model=model;self.history_mode=history_mode;self.horizon=horizon
        self.decay=nn.Parameter(torch.zeros(4)) if model=="grud" else None
        if model=="mlp":
            self.encoder=nn.Sequential(nn.Linear(inputs*history,width),nn.GELU(),nn.Dropout(.1),
                nn.Linear(width,width),nn.GELU())
        elif model in {"gru","lstm","bigru_attn","grud"}:
            family=nn.LSTM if model=="lstm" else nn.GRU
            self.encoder=family(inputs,width,batch_first=True,bidirectional=model=="bigru_attn")
            if model=="bigru_attn":
                self.attention=nn.Linear(width*2,1)
                width*=2
        elif model=="tcn":
            self.embed=nn.Conv1d(inputs,width,1)
            self.encoder=nn.Sequential(*(CausalBlock(width,d) for d in (1,2,4,8,16)))
        elif model=="patch":
            self.embed=nn.Linear(inputs*4,width)
            self.positions=nn.Parameter(torch.zeros(1,24,width))
            block=nn.TransformerEncoderLayer(width,4,width*2,dropout=.1,batch_first=True,
                norm_first=True,activation="gelu")
            self.encoder=nn.TransformerEncoder(block,2,enable_nested_tensor=False)
        else:
            raise ValueError(model)
        self.future=nn.Sequential(nn.Linear(future+static,width//2),nn.GELU())
        self.read=nn.Sequential(nn.Linear(width+width//2,width),nn.GELU(),
                                nn.Dropout(.1),nn.Linear(width,4))

    def forward(self,x,exogenous,static):
        # Last 12 features are lagged EVI/GPP values, valid mask and age.
        if self.decay is not None:
            value,mask,age=x[:,:,-12:-8],x[:,:,-8:-4],x[:,:,-4:]
            gamma=torch.exp(-F.softplus(self.decay)*age)
            x=torch.cat([x[:,:,:-12],value*gamma,mask,age],dim=-1)
        if self.model=="mlp":
            h=self.encoder(x.flatten(1))
        elif self.model in {"gru","lstm","bigru_attn","grud"}:
            out,_=self.encoder(x)
            if self.model=="bigru_attn":
                h=(out*torch.softmax(self.attention(out),dim=1)).sum(dim=1)
            else:
                h=out[:,-1]
        elif self.model=="tcn":
            h=self.encoder(self.embed(x.transpose(1,2)))[:,:,-1]
        else:
            patches=x.unfold(1,4,2).flatten(2)
            e=self.embed(patches)+self.positions[:,:patches.size(1)]
            h=self.encoder(e).mean(dim=1)
        fuse=self.future(torch.cat([exogenous,static[:,None,:].expand(-1,self.horizon,-1)],dim=-1))
        return self.read(torch.cat([h[:,None,:].expand(-1,self.horizon,-1),fuse],dim=-1))


def known_target_context(weather,task,targets,sites):
    # T3 reads only pre-known calendar entries, never array slices of future
    # temperature, VPD, soil moisture or measured ecological quality.
    if task=="T3":
        x=np.zeros((*targets.shape,weather.shape[-1]),dtype=np.float32)
        x[:,:,-3:]=weather[targets,sites[:,None],-3:]
        return x
    return np.asarray(weather[targets,sites[:,None]],dtype=np.float32)


def compute_seasonal(eco,cal,train_site,train_years):
    yy=np.unique(cal[:,3]);yearly={}
    for y in train_years:
        vals=np.asarray(eco[cal[:,3]==y][:,train_site,:])
        yearly[y]=(np.nansum(vals,axis=1,dtype=np.float64),np.isfinite(vals).sum(axis=1))
    sums=np.zeros((46,4),np.float64);counts=np.zeros((46,4),np.int64)
    reference=np.full((len(yy),46,4),np.nan,np.float32)
    for i,y in enumerate(yy):
        np.divide(sums,counts,out=reference[i],where=counts>0,casting="unsafe")
        if y in yearly:
            a,b=yearly[y];sums+=a;counts+=b
    return reference.reshape(-1,4)


def find_windows(y,cal,sites,times,horizon,season):
    pairs=[]
    for t in times:
        z=np.asarray(y[t:t+horizon,sites,:])
        mask=(np.isfinite(z)&np.isfinite(season[t:t+horizon,None,:])).any(axis=(0,2))
        good=sites[mask]
        pairs.append(np.column_stack([np.full(len(good),t,dtype=np.int32),good.astype(np.int32)]))
    return np.concatenate(pairs) if pairs else np.empty((0,2),dtype=np.int32)


def scale(a):
    center=np.nanmean(a,axis=0);sigma=np.nanstd(a,axis=0)
    return np.where(np.isfinite(center),center,0),np.where(np.isfinite(sigma)&(sigma>1e-6),sigma,1)


class Data:
    def __init__(self,task,history,horizon,fold,seed,exclude_2014="none"):
        self.task=task;self.history=history;self.horizon=horizon
        self.cal=np.load(PACK/"calendar.npy",allow_pickle=False)
        self.y=np.load(PACK/"ecology.npy",mmap_mode="r")
        self.x=np.load(PACK/"weather.npy",mmap_mode="r")
        self.context=np.load(PACK/"context.npy",mmap_mode="r")
        self.area=np.load(PACK/"area.npy",mmap_mode="r")
        self.grid=pd.read_parquet(PACK/"grid_registry.parquet")
        tm=legal_target_windows(self.cal,task,horizon)
        cy=self.cal[tm,3]
        if fold.startswith("dev_time_"):
            cfg=next(d for d in CFG["splits"]["temporal_development"] if d["id"]==fold)
            a,b=cfg["train"];c,d=cfg["validation"]
            tr_sites=np.flatnonzero(~self.grid.space_reserved);te_sites=tr_sites
        elif fold.startswith("dev_space_"):
            k=int(fold.rsplit("_",1)[1]);a,b,c,d=2003,2014,2006,2014
            tr_sites=np.flatnonzero((~self.grid.space_reserved)&self.grid.development_fold.ne(k))
            te_sites=np.flatnonzero(self.grid.development_fold.eq(k))
            assert not set(self.grid.block_2.iloc[tr_sites])&set(self.grid.block_2.iloc[te_sites])
        else:
            raise ValueError(fold)
        train_years=set(range(a,b+1))
        if exclude_2014 not in ("none","training","reference","evaluation"):
            raise ValueError(exclude_2014)
        if exclude_2014=="reference":
            train_years.discard(2014)
        self.season=compute_seasonal(self.y,self.cal,tr_sites,train_years)
        years_train=(cy>=max(a+3,2006))&(cy<=b)
        if exclude_2014=="training":
            years_train&=(cy!=2014)
        self.train=find_windows(self.y,self.cal,tr_sites,tm[years_train],horizon,self.season)
        years_eval=(cy>=c)&(cy<=d)
        if exclude_2014=="evaluation":
            years_eval&=(cy!=2014)
        self.dev=find_windows(self.y,self.cal,te_sites,tm[years_eval],horizon,self.season)
        assert len(self.train)>1000 and len(self.dev)>1000
        r=np.random.default_rng(seed)
        sample=self.train[r.choice(len(self.train),min(100000,len(self.train)),replace=False)]
        t,g=sample.T
        self.mx,self.sx=scale(np.asarray(self.x[t,g]))
        self.ms,self.ss=scale(np.asarray(self.context[t//46,g]))
        self.my,self.sy=scale(np.asarray(self.y[t,g]))
        self.target_sd=scale(np.asarray(self.y[t,g])-self.season[t])[1]
        self.lags=np.arange(history,0,-1)

    @staticmethod
    def norm(x,mu,s):
        q=(x-mu)/s
        return np.where(np.isfinite(q),q,0).astype(np.float32),np.isfinite(q).astype(np.float32)

    def batch(self,pairs,device,history_mode):
        t,j=pairs.T
        indices=t[:,None]-self.lags
        lag_x=np.asarray(self.x[np.maximum(0,indices),j[:,None]],dtype=np.float32)
        lag_x=np.where((indices>=0)[:,:,None],lag_x,np.nan)
        hist,m,age=historical_eco(self.y,self.cal,t,j,self.lags)
        h,mh=self.norm(hist,self.my,self.sy)
        if history_mode=="none":
            h=np.zeros_like(h);mh=np.zeros_like(mh);age=np.zeros_like(age)
        elif history_mode=="fill":
            mh=np.zeros_like(mh);age=np.zeros_like(age)
        elif history_mode=="mask":
            age=np.zeros_like(age)
        l,mask=self.norm(lag_x,self.mx,self.sx)
        data=np.concatenate([l,mask,h,mh,age/100],axis=-1)
        targets=t[:,None]+np.arange(self.horizon)
        c=known_target_context(self.x,self.task,targets,j)
        observed,cm=self.norm(c,self.mx,self.sx)
        if self.task=="T3":
            observed[:,:,:-3]=0;cm[:,:,:-3]=0
        extra=np.concatenate([observed,cm],axis=-1)
        raw=background_for_issue(self.context,t,j)
        z,zm=self.norm(raw,self.ms,self.ss)
        v=np.concatenate([z,zm],axis=-1)
        values=np.asarray(self.y[targets,j[:,None]],dtype=np.float32)
        # Compute prospective baseline from the issue year. Horizons are
        # within one calendar year as enforced by legal_target_windows.
        value=(values-self.season[targets])/self.target_sd
        finite=np.isfinite(value)
        conv=lambda a:torch.from_numpy(np.ascontiguousarray(a)).to(device,non_blocking=False)
        return tuple(map(conv,(data,extra,v,np.where(finite,value,0).astype(np.float32),finite.astype(np.float32))))


def capped_stratified(pairs,grid,calendar,limit,rng):
    if limit<=0 or limit>=len(pairs):
        return pairs[rng.permutation(len(pairs))]
    regions=grid.region.to_numpy()[pairs[:,1]]
    years=calendar[pairs[:,0],3]
    code=pd.factorize(pd.MultiIndex.from_arrays([regions,years]))[0]
    counts=np.bincount(code)
    selected=[]
    for i in range(len(counts)):
        idx=np.flatnonzero(code==i)
        count=min(len(idx),max(1,int(round(limit*len(idx)/len(pairs)))))
        selected.extend(rng.choice(idx,count,replace=False))
    return pairs[rng.permutation(selected)]


def evaluate(net,data,pairs,batch,device,history_mode,out=None):
    records=[]
    net.eval()
    with torch.no_grad():
        for s in range(0,len(pairs),batch):
            chunk=pairs[s:s+batch]
            a,b,c,y,m=data.batch(chunk,device,history_mode)
            v=net(a,b,c).cpu().numpy()*data.target_sd
            target=y.cpu().numpy()*data.target_sd
            finite=m.cpu().numpy().astype(bool)
            records.append((v,target,finite))
    p,y,valid=[np.concatenate([e[k] for e in records]) for k in range(3)]
    delta=p-y
    aggregate=float(np.abs((delta/data.target_sd)[valid]).mean())
    if out is not None:
        np.savez_compressed(out,indices=pairs,prediction=p,target=np.where(valid,y,np.nan),
                            mask=valid,target_units=np.asarray(["EVI","kg C/m2/day","EVI","kg C/m2/day"]))
    score=[]
    for k in [0,3,7]:
        if k>=p.shape[1]:
            continue
        for j,target in enumerate(("EVI_NF","GPP_NF","EVI_PF","GPP_PF")):
            eligible=valid[:,k,j]
            if not eligible.any():
                continue
            dx=delta[eligible,k,j]
            zy=y[eligible,k,j]
            vv=p[eligible,k,j]
            n=eligible.sum()
            sites=pairs[eligible,1]
            count=np.bincount(sites,minlength=len(data.grid))
            w=1/count[sites]
            avg=lambda a:np.average(a,weights=w)
            zy0=zy-avg(zy);vv0=vv-avg(vv)
            variance=avg(zy0*zy0);mse=avg(dx*dx)
            scale=np.sqrt(variance*avg(vv0*vv0))
            score.append({"horizon":k+1,"target":target,"n":int(n),"grid_count":int(np.count_nonzero(count)),
                     "MAE":float(avg(np.abs(dx))),"RMSE":float(np.sqrt(mse)),
                     "R2":float(1-mse/variance) if variance>0 else None,
                     "correlation":float(avg(zy0*vv0)/scale) if scale>0 else None,
                     "bias":float(avg(dx))})
    return aggregate,score


def train(args):
    if args.task=="T3" and args.model=="bigru_attn":
        raise ValueError("T3 has no bidirectional model in the registered matrix")
    if args.epochs<10:
        raise ValueError("Fewer than 10 epochs are not reported as training evidence")
    if not (PACK/"receipt.json").exists():
        raise RuntimeError("Build reusable lawful sequence arrays first")
    seed=args.seed
    torch.set_num_threads(2);random.seed(seed);torch.manual_seed(seed)
    if torch.cuda.is_available() and args.device.startswith("cuda"):
        device=torch.device(args.device);torch.cuda.set_per_process_memory_fraction(.22,device)
    else:
        device=torch.device("cpu")
    rng=np.random.default_rng(seed)
    data=Data(args.task,args.history,args.horizon,args.fold,seed)
    out=ROOT/"runs/sequence"/args.run_id
    out.mkdir(parents=True,exist_ok=False)
    selected=capped_stratified(data.train,data.grid,data.cal,args.train_cap,rng)
    val=capped_stratified(data.dev,data.grid,data.cal,args.validation_cap,rng)
    a,b,c,*_=data.batch(selected[:4],device,args.history_mode)
    model=Forecast(args.model,args.width,a.shape[-1],b.shape[-1],c.shape[-1],args.history,args.horizon,
                   args.history_mode).to(device)
    opt=torch.optim.AdamW(model.parameters(),lr=args.rate)
    config=vars(args)|{"device_actual":str(device),"full_training_window_count":len(data.train),
       "training_sample_windows":len(selected),"validation_windows":len(val),"actual_parameters":sum(p.numel() for p in model.parameters()),
       "sealed_year_history_mask":True,"code":provenance([Path(__file__)])}
    save_json(out/"config.json",config)
    curve=[];best=float("inf");bad=0;start=time.monotonic();processed=0
    for epoch in range(1,args.epochs+1):
        model.train()
        scan=selected[rng.permutation(len(selected))]
        total=0.;labels=0
        for first in range(0,len(scan),args.batch):
            a,b,c,y,m=data.batch(scan[first:first+args.batch],device,args.history_mode)
            opt.zero_grad(set_to_none=True)
            prediction=model(a,b,c)
            numeric=F.smooth_l1_loss(prediction,y,reduction="none")
            loss=(numeric*m).sum()/m.sum().clamp_min(1)
            if not torch.isfinite(loss).item():
                raise FloatingPointError(f"Nonfinite loss epoch {epoch}")
            loss.backward();nn.utils.clip_grad_norm_(model.parameters(),2.0)
            opt.step()
            n=int(m.sum().item())
            total+=float(loss.item())*n;labels+=n
        processed+=len(scan)
        value,_=evaluate(model,data,val,args.batch,device,args.history_mode)
        curve.append({"epoch":epoch,"train_masked_huber":total/max(labels,1),"evaluation_standardized_mae":value,
            "observed_targets":labels,"training_windows":len(scan),"elapsed_seconds":time.monotonic()-start})
        if value<best:
            best=value;best_epoch=epoch;bad=0
            torch.save(model.state_dict(),out/"best_weights.pt")
        else:
            bad+=1
        pd.DataFrame(curve).to_csv(out/"train_curve.csv",index=False)
        print("R2_TRAIN",args.run_id,epoch,round(curve[-1]["train_masked_huber"],5),
              round(value,6),labels,flush=True)
        if epoch>=CFG["training"]["minimum_epochs_before_early_stop"] and bad>=CFG["training"]["patience"]:
            break
    model.load_state_dict(torch.load(out/"best_weights.pt",map_location=device))
    _,metrics=evaluate(model,data,val,args.batch,device,args.history_mode,out/"predictions.npz")
    pd.DataFrame(metrics).to_csv(out/"validation_metrics.csv",index=False)
    save_json(out/"receipt.json",{"status":"REAL_PILOT_TRAINED" if args.pilot else "DEVELOPMENT_TRAINED",
              "epochs":len(curve),"best_epoch":best_epoch,"evaluated_windows":len(val),
              "trained_unique_windows":len(selected),"processed_windows":processed,"elapsed_seconds":time.monotonic()-start,
              "peak_gpu_allocated_bytes":torch.cuda.max_memory_allocated(device) if device.type=="cuda" else None,
              "family_full_matrix_complete":False,"task":args.task,"model":args.model})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--task",choices=["T2","T3"],required=True)
    p.add_argument("--model",choices=ARCHITECTURES,required=True)
    p.add_argument("--run-id",required=True)
    p.add_argument("--device",default="cuda:0")
    p.add_argument("--fold",default="dev_time_2")
    p.add_argument("--batch",type=int,default=256)
    p.add_argument("--width",type=int,default=64)
    p.add_argument("--history",type=int,choices=[12,24,46],default=24)
    p.add_argument("--horizon",type=int,choices=[1,8],default=8)
    p.add_argument("--epochs",type=int,default=40)
    p.add_argument("--train-cap",type=int,default=120000)
    p.add_argument("--validation-cap",type=int,default=0)
    p.add_argument("--history-mode",choices=["none","fill","mask","age"],default="age")
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--rate",type=float,default=.0003)
    p.add_argument("--pilot",action="store_true")
    train(p.parse_args())


