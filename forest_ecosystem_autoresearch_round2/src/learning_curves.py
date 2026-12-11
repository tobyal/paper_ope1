"""Same-target development learning curves for the principal F02 baselines."""

import argparse
from pathlib import Path
import time

import joblib
import numpy as np
import pandas as pd
import torch

from . import event_benchmark as event
from .common import ROOT, provenance, read_json, save_json, sha, split_registry
from .common_transfer import TABULAR
from .sequence_baselines import TARGETS, features, fit_estimator
from .sequence_models import Data, capped_stratified

OUT=ROOT/"runs/F02_learning_curves"
FAMILIES={"GAM":("gam4","gam6"),"RF":("rf8","rf14"),"XGB":("xgb3","xgb6")}


def sequence_train(data, ids):
    rng=np.random.default_rng(42)
    chunks=[]
    for sample in np.array_split(ids,max(1,len(ids)//4096)):
        x,y,m=features(data,sample)
        row=np.tile(np.arange(len(sample)),2)
        lead=np.r_[np.zeros(len(sample),dtype=int),rng.integers(data.horizon,size=len(sample))]
        chunks.append((x[row,lead],y[row,lead],m[row,lead]))
    return tuple(np.concatenate(v) for v in zip(*chunks))


def summarize(actual,pred,sites):
    error=np.abs(actual-pred)
    counts=pd.Series(sites).value_counts()
    w=1/pd.Series(sites).map(counts).to_numpy()
    return float(np.average(error,weights=w)),float(np.sqrt(np.average(error**2,weights=w)))


def sequence(task,family,out):
    data=Data(task,24,8,"dev_time_2",42)
    choices=[v for v in FAMILIES[family] if v in TABULAR[task]]
    roots=[ROOT/"runs/sequence_baselines"/f"{task}_{m}_dev_time_2_s42" for m in choices]
    def score(root):
        f=pd.read_csv(root/"metrics.csv").query('scope=="national" and weight=="equal_grid"')
        return f.skill_vs_seasonal.mean()
    best=max(roots,key=score)
    recovered=joblib.load(best/"parameters.joblib")["estimators"]
    existing=read_json(best/"receipt.json")
    assert existing["full_split_support"] and existing["train_windows"]>50000
    evaluation=capped_stratified(data.dev,data.grid,data.cal,6000,np.random.default_rng(315))
    vc,vy,vm=features(data,evaluation)
    rows=[]
    fitted_models={}
    for cap in (15000,45000,existing["train_windows"]):
        start=time.monotonic()
        use_existing=cap==existing["train_windows"]
        choice=capped_stratified(data.train,data.grid,data.cal,cap,np.random.default_rng(42))
        if not use_existing:
            x,y,m=sequence_train(data,choice)
        for target,k in zip(TARGETS,range(4)):
            use=vm[:,0,k]
            name=existing["model"]
            model=recovered[k] if use_existing else fit_estimator(name,x[m[:,k]],y[m[:,k],k],42)
            truth=vy[use,0,k]*data.target_sd[k]
            pred=model.predict(vc[use,0])*data.target_sd[k]
            mae,rmse=summarize(truth,pred,evaluation[use,1])
            ntrain=existing["train_windows"] if use_existing else len(choice)
            rows.append({"task":task,"family":family,"model":name,"target":target,"training_origins":ntrain,
                         "training_target_rows":None if use_existing else int(m[:,k].sum()),
                         "eligible_training_origins":len(data.train),"eval_count":int(use.sum()),
                         "mae":mae,"rmse":rmse,"reused":use_existing,
                         "source_hash":sha(best/"parameters.joblib") if use_existing else ""})
            if not use_existing:
                fitted_models[(cap,target)]=model
        print("F02_LEARNING_CURVE",task,family,cap,len(evaluation),time.monotonic()-start,flush=True)
    return rows,fitted_models


def t1(family,out):
    source=event.build()
    grid=split_registry()
    rows=[]
    fitted_models={}
    for metric in ("evi","gpp"):
        data=source[source.metric.eq(metric)].reset_index(drop=True)
        tr,va,yrs=event.roles(data,"dev_time_2")
        endpoint="dry_minus_pre_pair"
        table=pd.read_csv(event.OUT/"fits"/family/"metrics.csv")
        selected=table[(table.metric==metric)&(table.endpoint==endpoint)&(table.region_or_type=="national")
                       &table.fold.isin(event.FOLDS)].groupby("model").MAE.mean().idxmin()
        old=event.OUT/"fits"/family/f"{metric}_{endpoint}_dev_time_2_{selected}.joblib"
        model0=joblib.load(old)
        ref=event.baseline_reference(yrs,np.flatnonzero(grid.grid_id.isin(data.loc[tr,"grid_id"])))
        np.testing.assert_array_equal(ref,model0["seasonal_ref"])
        y=event.outcomes(data,metric,ref)[endpoint]
        eligible=np.flatnonzero(tr&np.isfinite(y))
        validation=np.flatnonzero(va&np.isfinite(y))
        eval_count=min(len(validation),9000)
        validation=np.sort(np.random.default_rng(315).choice(validation,eval_count,replace=False))
        values=data[event.FEATURES].to_numpy(dtype=np.float32)
        nfull=min(30000,len(eligible))
        for cap in sorted({min(6000,nfull),min(14000,nfull),nfull}):
            if cap==nfull:
                model,center=model0["model"],model0["center"]
            else:
                pick=np.sort(np.random.default_rng(42).choice(eligible,cap,replace=False))
                center=np.nanmedian(values[pick],axis=0)
                center=np.where(np.isfinite(center),center,0.)
                model,_,_=event.fit(selected,np.where(np.isfinite(values[pick]),values[pick],center),y[pick])
                fitted_models[(cap,metric)]=(model,center)
            x=values[validation]
            pred=model.predict(np.where(np.isfinite(x),x,center))
            mae,rmse=summarize(y[validation],pred,data.grid_id.to_numpy()[validation])
            rows.append({"task":"T1","family":family,"model":selected,"target":f"{metric}_{endpoint}",
                         "training_origins":cap,"training_target_rows":cap,"eligible_training_origins":len(eligible),
                         "eval_count":eval_count,"mae":mae,"rmse":rmse,"reused":cap==nfull,
                         "source_hash":sha(old) if cap==nfull else ""})
            print("F02_LEARNING_CURVE","T1",family,metric,cap,eval_count,flush=True)
    return rows,fitted_models


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("T1","T2","T3"))
    p.add_argument("family",choices=tuple(FAMILIES))
    a=p.parse_args()
    assert a.task!="T3" or a.family=="XGB"
    out=OUT/a.task/a.family
    out.mkdir(parents=True,exist_ok=True)
    if not (out/"receipt.json").exists():
        torch.set_num_threads(2)
        rows,models=t1(a.family,out) if a.task=="T1" else sequence(a.task,a.family,out)
        results=pd.DataFrame(rows)
        assert results.groupby("target").eval_count.nunique().eq(1).all()
        assert results.groupby("target").training_origins.nunique().ge(2).all()
        results.to_csv(out/"results.csv",index=False)
        joblib.dump(models,out/"additional_models.joblib",compress=3)
        save_json(out/"receipt.json",{"status":"PASS","rows":len(results),"task":a.task,"family":a.family,
           "development_fold":"dev_time_2","validation":"fixed common target sample across training caps",
           "sampling":"T1 uniform within eligible training outcomes; T2/T3 proportionately stratified by year and region; equal-grid error",
           "provenance":provenance([Path(__file__)])})
