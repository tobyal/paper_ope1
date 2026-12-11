"""Common legal T2/T3 inputs and national evaluations for simple/strong baselines."""
import argparse
from pathlib import Path
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import SplineTransformer, StandardScaler
import torch

from .common import ROOT, parquet_atomic, provenance, save_json
from .sequence_data import historical_eco
from .sequence_models import Data, capped_stratified

TASKS=("T2","T3")
FOLDS=("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2")
FAMILIES=("seasonal","persistence","ridge","gam4","gam6","rf8","rf14","xgb3","xgb6")
TARGETS=("EVI_NF","GPP_NF","EVI_PF","GPP_PF")



def features(data,ids,history_mode="age"):
    hist,future,static,y,mask=[t.numpy() for t in data.batch(ids,torch.device("cpu"),history_mode)]
    short=hist[:,-4:].mean(axis=1)
    medium=hist[:,-12:].mean(axis=1)
    long=hist.mean(axis=1)
    context=np.concatenate([hist[:,-1],hist[:,-2],short,medium,long,static],axis=1)
    issued=np.broadcast_to(context[:,None,:],(len(ids),data.horizon,context.shape[-1]))
    horizon=np.broadcast_to(np.linspace(0,1,data.horizon,dtype=np.float32)[None,:,None],(len(ids),data.horizon,1))
    return np.concatenate([issued,future,horizon],axis=-1),y,mask.astype(bool)


def prior_anomaly(data,ids):
    t,g=ids.T
    lags=np.arange(data.history,0,-1)
    values,valid,_=historical_eco(data.y,data.cal,t,g,lags)
    prior_time=t[:,None]-lags
    baseline=data.season[np.maximum(prior_time,0)]
    valid&=np.isfinite(baseline)
    # Select latest usable deviation from the historical period's own baseline.
    sequence=np.arange(len(lags)).reshape(1,-1,1)
    e=np.max(np.where(valid,sequence,-1),axis=1)
    latest=np.take_along_axis(values-baseline,np.maximum(e,0)[:,None,:],axis=1)[:,0]
    fallback=e<0
    return np.where(fallback,0,latest),fallback


def fit_estimator(model,X,y,seed):
    if model=="ridge":
        m=make_pipeline(StandardScaler(),Ridge(alpha=10))
    elif model.startswith("gam"):
        m=make_pipeline(SplineTransformer(n_knots=int(model[-1]),degree=3,knots="uniform",
                             extrapolation="linear",include_bias=False),Ridge(alpha=10))
    elif model.startswith("rf"):
        m=RandomForestRegressor(n_estimators=70,max_depth=int(model[2:]),min_samples_leaf=30,
              max_features=.5,max_samples=.75,n_jobs=3,random_state=seed)
    else:
        from xgboost import XGBRegressor
        m=XGBRegressor(max_depth=int(model[-1]),n_estimators=130,learning_rate=.06,
             colsample_bytree=.8,subsample=.85,tree_method="hist",n_jobs=3,random_state=seed)
    return m.fit(X,y)


def summaries(df,model,task,fold):
    records=[]
    for (lead,label),g in df.groupby(["lead","target"],sort=True,observed=True):
        chunks=[("national","All",g)]
        chunks.extend(("region",str(k),x) for k,x in g.groupby("region",observed=True))
        chunks.extend(("season",str(k),x) for k,x in g.groupby("quarter",observed=True))
        for scope,level,h in chunks:
            y=h.observed_anomaly.to_numpy(dtype=np.float64);p=h.predicted_anomaly.to_numpy(dtype=np.float64)
            e=p-y; raw=np.abs(e)-np.abs(y)
            count=h.grid_id.value_counts()
            for weight in ("equal_grid","area"):
                w=h.grid_id.map(1/count).to_numpy()
                if weight=="area":
                    w=w*h.area_million_m2.to_numpy()
                if w.sum()<=0:
                    continue
                mean=lambda a:np.average(a,weights=w)
                yy=y-mean(y);pp=p-mean(p)
                var=mean(yy*yy);pvar=mean(pp*pp)
                block=h.block_2.to_numpy()
                cl=pd.Series(w*(raw-mean(raw))).groupby(block).sum()
                bn=len(cl)
                d=float(np.sqrt(np.sum(cl**2)*bn/(bn-1))/w.sum()) if bn>1 else np.nan
                records.append({"model":model,"task":task,"fold":fold,"lead":lead,"target":label,
                    "scope":scope,"stratum":level,"weight":weight,"support":len(h),"grids":len(count),
                    "blocks":bn,"unit":"EVI" if "EVI" in label else "kg C m-2 day-1",
                    "mae":mean(abs(e)),"rmse":np.sqrt(mean(e*e)),"R2":1-mean(e*e)/var if var>0 else np.nan,
                    "correlation":mean(yy*pp)/np.sqrt(var*pvar) if var*pvar>0 else np.nan,
                    "bias":mean(e),"skill_vs_seasonal":1-mean(np.abs(e))/mean(np.abs(y)) if mean(np.abs(y))>0 else np.nan,
                    "paired_delta_mae":mean(raw),"paired_delta_lower":mean(raw)-1.96*d,"paired_delta_upper":mean(raw)+1.96*d,
                    "natural_fallbacks":int(h.fallback.sum())})
    return pd.DataFrame(records)


def run(data,model,selected,args):
    root=ROOT/"runs/sequence_baselines"/f"{args.task}_{model}_{args.fold}_s{args.seed}"
    root.mkdir(parents=True,exist_ok=True)
    if (root/"receipt.json").exists():
        return
    start=time.monotonic()
    estimators=[]
    if model not in ("seasonal","persistence"):
        # Shared stratified origin sample across all model families. One sampled
        # legal lead per origin plus fixed lead 1 controls matrix memory.
        rng=np.random.default_rng(args.seed)
        train=[]
        for ids in np.array_split(selected,max(1,len(selected)//4096)):
            x,z,m=features(data,ids)
            row=np.arange(len(ids));lead=rng.integers(data.horizon,size=len(ids))
            idx=np.r_[np.zeros(len(ids),int),lead];repeat=np.tile(row,2)
            train.append((x[repeat,idx],z[repeat,idx],m[repeat,idx]))
        x,y,m=[np.concatenate([d[k] for d in train]) for k in range(3)]
        del train
        for g,label in enumerate(TARGETS):
            i=m[:,g]
            assert i.sum()>100
            est=fit_estimator(model,x[i],y[i,g],args.seed)
            estimators.append(est)
            print("SEQ_TABULAR_FIT",args.task,args.fold,model,label,int(i.sum()),flush=True)
    joblib.dump({"estimators":estimators,"seasonal_ref":data.season,"target_scale":data.target_sd,
                 "norm":{"weather_mean":data.mx,"weather_scale":data.sx,"context_mean":data.ms,
                         "context_scale":data.ss,"ecology_mean":data.my,"ecology_scale":data.sy}},
                root/"parameters.joblib")
    leads=[h for h in (1,4,8) if h<=data.horizon]
    predictions=[]
    names=np.asarray(TARGETS)
    val=data.dev if not args.val_cap else capped_stratified(data.dev,data.grid,data.cal,args.val_cap,
                                                          np.random.default_rng(8192))
    # Stream every sanctioned target origin; persist evaluation partitions and
    # aggregate from the same predictions emitted here.
    for part,ids in enumerate(np.array_split(val,max(1,int(np.ceil(len(val)/22000))))):
        path=root/f"predictions/part={part:03}.parquet"
        if path.exists():
            continue
        x,y,m=features(data,ids)
        old,fallback=prior_anomaly(data,ids) if model=="persistence" else (np.zeros((len(ids),4)),
                                                                        np.zeros((len(ids),4),dtype=bool))
        keys=[]
        t,j=ids.T
        for step in leads:
            k=step-1
            if estimators:
                old=np.column_stack([est.predict(x[:,k])*data.target_sd[n] for n,est in enumerate(estimators)])
            result=np.concatenate([old,old[:,2:]-old[:,:2]],axis=1)
            obs=y[:,k]*data.target_sd
            obs=np.concatenate([obs,obs[:,2:]-obs[:,:2]],axis=1)
            keep=m[:,k]; keep=np.concatenate([keep,keep[:,:2]&keep[:,2:]],axis=1)
            back=np.concatenate([fallback,fallback[:,:2]|fallback[:,2:]],axis=1)
            ii,component=np.nonzero(keep)
            gg=j[ii]
            f=data.grid.iloc[gg][["grid_id","region","block_2"]].reset_index(drop=True)
            f["target"]=np.r_[names,["EVI_PF_minus_NF","GPP_PF_minus_NF"]][component]
            f["origin_day"]=data.cal[t[ii],0]
            f["lead"]=step
            f["quarter"]=np.minimum(4,(t[ii]%46+k)//12+1)
            f["observed_anomaly"]=obs[ii,component].astype(np.float32)
            f["predicted_anomaly"]=result[ii,component].astype(np.float32)
            f["fallback"]=back[ii,component]
            wa=data.area[t[ii]//46,gg]
            f["area_million_m2"]=np.where(component<4,wa[np.arange(len(wa)),np.minimum(component//2,1)],wa.min(axis=1))
            keys.append(f)
        joined=pd.concat(keys,ignore_index=True)
        assert len(joined)>0 and np.isfinite(joined.predicted_anomaly).all()
        parquet_atomic(joined,path)
        predictions.append(len(joined))
    outputs=sorted((root/"predictions").glob("*.parquet"))
    metrics=[]
    for lead in leads:
        df=pd.concat([pd.read_parquet(p,filters=[("lead","==",lead)]) for p in outputs],ignore_index=True)
        assert not df.duplicated(["grid_id","origin_day","lead","target"]).any()
        metrics.append(summaries(df,model,args.task,args.fold))
        del df
    tab=pd.concat(metrics,ignore_index=True)
    tab.to_csv(root/"metrics.csv",index=False)
    save_json(root/"receipt.json",{"status":"PASS","task":args.task,"model":model,"split":args.fold,
        "seed":args.seed,"train_windows":len(selected),"eligible_train_origins":len(data.train),
        "evaluated_origins":len(val),"full_split_support":len(val)==len(data.dev),"validation_partitions":len(outputs),
        "elapsed_seconds":time.monotonic()-start,"historical_data_only":args.task=="T3",
        "trained_without_target_qa":True,"embargoed_targets_read":False,"provenance":provenance([Path(__file__)])})
    print("SEQ_TABULAR_FINISHED",args.task,model,args.fold,len(val),flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--task",choices=TASKS,required=True)
    parser.add_argument("--fold",choices=FOLDS,default="dev_time_2")
    parser.add_argument("--models",nargs="+",choices=FAMILIES,default=["seasonal","persistence","ridge"])
    parser.add_argument("--train-cap",default=120000,type=int)
    parser.add_argument("--val-cap",default=0,type=int)
    parser.add_argument("--seed",default=42,type=int)
    a=parser.parse_args()
    torch.set_num_threads(2)
    data=Data(a.task,24,8,a.fold,a.seed)
    train=capped_stratified(data.train,data.grid,data.cal,a.train_cap,np.random.default_rng(a.seed))
    for model in a.models:
        run(data,model,train,a)


if __name__=="__main__":
    main()



