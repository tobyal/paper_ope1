"""Refit representative T1/T2 comparisons under registered robustness changes."""
import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch

from .common import EMBARGO, OPENED, PRIOR, ROOT, parquet_atomic, provenance, save_json, split_registry
from .event_benchmark import baseline_reference, outcomes
from .event_view import day_ranges, load_events, windows
from .hydro import END, START, V1
from .observation_resume import summarize
from .sequence_baselines import features, fit_estimator
from .sequence_data import PACK
from .sequence_models import Data, capped_stratified

OUT=ROOT/"runs/H_resume"
METHODS=("ridge","xgb3")
METRICS=("evi","gpp")
DEF=("r01","strict","independent","shallow","historical")
WINDOWS=(8,16,32,64)


def ledgers():
    result={k:load_events(k) for k in ("r01","strict","independent")}
    cs=["hydro_event_id","grid_id","year","onset_idx","dry_idx","stop_idx","status","drought_type","dry_pentads"]
    for k,f in (("shallow",V1/"events/shallow_0_28cm_r01.parquet"),
                ("historical",PRIOR/"runs/completion_r03/tables/hydro_events_historical.parquet")):
        a=pd.read_parquet(f,columns=cs)
        a=a[a.status.eq("accepted")].sort_values(["grid_id","dry_idx"]).copy()
        a["next_onset"]=a.groupby("grid_id",observed=True).onset_idx.shift(-1).fillna(len(START)).astype(int)
        a["previous_stop"]=a.groupby("grid_id",observed=True).stop_idx.shift().fillna(0).astype(int)
        result[k]=a[a.year.isin(OPENED)]
    return result


def cohort_cache():
    dest=OUT/"event_cohorts"
    dest.mkdir(parents=True,exist_ok=True)
    if (dest/"receipt.json").exists():
        return
    eco=np.load(PACK/"ecology.npy",mmap_mode="r")
    wx=np.load(PACK/"weather.npy",mmap_mode="r")
    area=np.load(PACK/"area.npy",mmap_mode="r")
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    grid=split_registry()
    keyed=pd.Index(grid.grid_id)
    rows=[]
    for name,events in ledgers().items():
        for year in OPENED:
            out=dest/f"definition={name}"/f"year={year}"/"examples.parquet"
            if out.exists():
                continue
            c=cal[cal[:,3]==year];use=eco[cal[:,3]==year];x=wx[cal[:,3]==year]
            a=events[events.year.eq(year)].copy()
            a=a.merge(grid[["grid_id","space_reserved","development_fold","region","block_2","block_4"]],
                      on="grid_id",suffixes=("_old",""),validate="many_to_one")
            f=[]
            for i in range(0,len(a),2048):
                j=a.iloc[i:i+2048].copy()
                g=keyed.get_indexer(j.grid_id)
                y=use[:,g].transpose(1,0,2)
                wx0=x[np.searchsorted(c[:,0],START[j.dry_idx],side="right").clip(1,len(c))-1,g,:10]
                for k,xn in enumerate(("water","shallow","l1","l2","l3","temp","vpd","precip","rad","dew")):
                    j[xn]=wx0[:,k]
                j["duration_days"]=(START[j.stop_idx]-START[j.onset_idx]).astype(int)
                j["formation_days"]=(START[j.dry_idx]-START[j.onset_idx]).astype(int)
                j["area"]=area[year-2003,g].min(axis=1)
                j["sin"]=np.sin(2*np.pi*(START[j.dry_idx]-c[0,0])/365.25)
                j["cos"]=np.cos(2*np.pi*(START[j.dry_idx]-c[0,0])/365.25)
                j["low_day"]=START[j.dry_idx]
                bits=1<<np.arange(46,dtype=np.uint64)
                for n in WINDOWS:
                    for phase,(left,right) in windows(j,n).items():
                        r=day_ranges(c,left,right)&np.isfinite(y)
                        common=r&r[:,:,[2,3,0,1]]
                        valid=common.sum(axis=1)
                        raw=(np.where(common,y,0)).sum(axis=1)
                        raw=np.divide(raw,valid,out=np.full_like(raw,np.nan),where=valid>0)
                        bit=(common*bits[None,:,None]).sum(axis=1)
                        for k,component in enumerate(("evi_nf","gpp_nf","evi_pf","gpp_pf")):
                            j[f"{phase}_{n}_{component}"]=raw[:,k]
                            j[f"{phase}_{n}_{component}_mask"]=bit[:,k]
                        for k,metric in enumerate(METRICS):
                            j[f"{phase}_{n}_{metric}_paired_n"]=valid[:,k]
                f.append(j)
            if f:
                v=pd.concat(f,ignore_index=True)
                cols=[col for col in v if ("_mask" in col and col.startswith(("pre_","dry_","post_")))]
                keep=v[[col for col in v if col.endswith("_paired_n")]].gt(0).any(axis=1)
                v=v[keep].copy()
                parquet_atomic(v,out)
                rows.append({"definition":name,"year":year,"events":len(v),"fields":len(v.columns)})
                print("H02_NATIVE_EXPOSURE_COHORT",name,year,len(v),flush=True)
    all_paths=sorted(dest.rglob("examples.parquet"))
    counts=pd.DataFrame(rows)
    if not counts.empty:
        counts.to_csv(dest/"cohort_counts.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(all_paths),"partitions":[str(x.relative_to(ROOT)) for x in all_paths],
                            "provenance":provenance([Path(__file__)])})


def expected(window_mask,reference):
    bits=1<<np.arange(46,dtype=np.uint64)
    use=(window_mask.to_numpy(dtype=np.uint64)[:,None]&bits)!=0
    n=use.sum(axis=1)
    return np.divide(np.where(use,reference[None,:],0.).sum(axis=1),n,out=np.full(len(n),np.nan),where=n>0)


def event_y(f,metric,n,ref):
    k=METRICS.index(metric)
    raw={}
    for p in ("pre","dry","post"):
        save={}
        for z,j in (("nf",k),("pf",k+2)):
            name=f"{p}_{n}_{metric}_{z}"
            save[z]=f[name]-expected(f[name+"_mask"],ref[:,j])
        raw[p]=save["pf"]-save["nf"]
    return raw["dry"]-raw["pre"],raw["post"]


def event_robustness():
    cohort_cache()
    group=OUT/"event_cohorts"
    dest=OUT/"event_refits"
    dest.mkdir(exist_ok=True,parents=True)
    ids=split_registry()
    src=np.load(PACK/"ecology.npy",mmap_mode="r")
    exp=[]
    results=[]
    # Coordinate and physics budget is fixed across one-factor changes.
    features0=["water","shallow","l1","l2","l3","temp","vpd","precip","rad","dew",
               "duration_days","formation_days","area","sin","cos"]
    variants=[(x,32,"mean",1,"none") for x in DEF]
    variants.extend(("r01",w,"mean",1,"none") for w in (8,16,64))
    variants += [("r01",32,k,1,"none") for k in ("median","harmonic")]
    variants += [("r01",32,"mean",i,r) for i,r in [(2,"none"),(1,"training"),(1,"reference"),(1,"evaluation")]]
    for name,n,baseline,min_periods,drop14 in variants:
        root=dest/f"{name}_{n}_{baseline}_{min_periods}_{drop14}"
        root.mkdir(parents=True,exist_ok=True)
        if (root/"results.csv").exists():
            results.extend(pd.read_csv(root/"results.csv").to_dict("records"))
            continue
        fs=sorted((group/f"definition={name}").glob("year=*/examples.parquet"))
        selected=[]
        for f in fs:
            need=["year","hydro_event_id","grid_id","block_2","block_4","region","space_reserved","development_fold",
                "drought_type","low_day",*features0]+[f"{p}_{n}_{m}_{k}{z}" for p in ("pre","dry","post")
                for m in METRICS for k in ("nf","pf") for z in ("","_mask")]+[f"{p}_{n}_{m}_paired_n"
                for p in ("pre","dry","post") for m in METRICS]
            selected.append(pd.read_parquet(f,columns=need))
        a=pd.concat(selected,ignore_index=True)
        assert not set(a.year)&EMBARGO
        records=[]
        for role in ("dev_time","dev_space","temporal","spatial","joint"):
            dev=~a.space_reserved
            if role=="dev_time":
                train=dev&a.year.le(2012);val=dev&a.year.between(2013,2014)
            elif role=="dev_space":
                train=dev&a.year.le(2014)&a.development_fold.ne(0);val=dev&a.year.le(2014)&a.development_fold.eq(0)
            else:
                train=dev&a.year.le(2014)
                val={"temporal":dev&a.year.ge(2017),"spatial":~dev&a.year.le(2014),"joint":~dev&a.year.ge(2017)}[role]
            fit_y=sorted(a.loc[train,"year"].unique())
            if drop14=="training":
                train&=a.year.ne(2014)
            if drop14=="evaluation":
                val&=a.year.ne(2014)
            if drop14=="reference":
                fit_y=[x for x in fit_y if x!=2014]
            training_sites=np.flatnonzero(ids.grid_id.isin(a.loc[train,"grid_id"]))
            ref=baseline_reference(fit_y,training_sites)
            if baseline=="median":
                aggregated=np.concatenate([src[(y-2003)*46:(y-2002)*46,training_sites] for y in fit_y],axis=1)
                ref=np.nanmedian(aggregated,axis=1)
            if baseline=="harmonic":
                t=np.arange(46)*2*np.pi/46
                x=np.column_stack([np.ones(46),np.sin(t),np.cos(t),np.sin(2*t),np.cos(2*t)])
                ref=x@np.linalg.lstsq(x,ref,rcond=None)[0]
            for metric in METRICS:
                y,post=event_y(a,metric,n,ref)
                count=a[f"dry_{n}_{metric}_paired_n"].ge(min_periods)&a[f"pre_{n}_{metric}_paired_n"].ge(min_periods)
                t=np.flatnonzero(train&np.isfinite(y)&count)
                v=np.flatnonzero(val&np.isfinite(y)&count)
                n_train=len(t)
                if min(len(t),len(v))<100:
                    records.append({"definition":name,"window":n,"baseline":baseline,"min_periods":min_periods,"drop2014_role":drop14,
                       "role":role,"metric":metric,"model":"support_audit","n_train":len(t),"n_test":len(v),"eligible":False})
                    continue
                t=np.sort(np.random.default_rng(737).choice(t,size=min(len(t),22000),replace=False))
                mid=a.iloc[t][features0].median().fillna(0)
                X=a.iloc[t][features0].fillna(mid);V=a.iloc[v][features0].fillna(mid)
                h=a.iloc[v][["hydro_event_id","grid_id","block_2","block_4","year","low_day"]].copy()
                h["target"]=y.iloc[v].to_numpy()
                h["observed_post"]=post.iloc[v].to_numpy()
                for m in METHODS:
                    model=fit_estimator(m,X,y.iloc[t],42)
                    h[m]=model.predict(V)
                    h["absolute_error"]=(h[m]-h.target).abs()
                    h["delta_abs_zero"]=h.absolute_error-h.target.abs()
                    f=summarize(h,"delta_abs_zero")
                    records.append({"definition":name,"window":n,"baseline":baseline,"min_periods":min_periods,
                      "drop2014_role":drop14,"role":role,"metric":metric,"model":m,"n_train":len(t),"eligible_train":n_train,"n_test":len(v),
                      "observed_contrast":h.target.mean(),"mae":h.absolute_error.mean(),"eligible":True,**f})
                    joblib.dump({"estimator":model,"medians":mid,"seasonal_reference":ref},
                                 root/f"{role}_{metric}_{m}.joblib",compress=3)
                parquet_atomic(h,root/f"{role}_{metric}_predictions.parquet")
        pd.DataFrame(records).to_csv(root/"results.csv",index=False)
        results+=records
        print("H02_REFIT_ACTUAL",name,n,baseline,min_periods,drop14,len(records),flush=True)
    pd.DataFrame(results).to_csv(dest/"all_results.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(results),"variants":[list(q) for q in variants],
                                   "provenance":provenance([Path(__file__)])})


def panel_2014():
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    dest=OUT/"panel_2014"
    dest.mkdir(parents=True,exist_ok=True)
    res=[]
    for task in ("T2","T3"):
        for excluded in ("none","training","reference","evaluation"):
            dev=Data(task,24,8,"dev_space_0",42,exclude_2014=excluded)
            tra=capped_stratified(dev.train,dev.grid,dev.cal,85000,np.random.default_rng(16))
            val=capped_stratified(dev.dev,dev.grid,dev.cal,45000,np.random.default_rng(95))
            x,y,m=features(dev,tra)
            q,z,ok=features(dev,val)
            x=x[:,0];y=y[:,0];m=m[:,0]
            q=q[:,0];z=z[:,0];ok=ok[:,0]
            answer=np.full_like(z,np.nan)
            for j in range(4):
                model=make_pipeline(StandardScaler(),Ridge(alpha=20)).fit(x[m[:,j]],y[m[:,j],j])
                a=model.predict(q[ok[:,j]])*dev.target_sd[j]
                answer[ok[:,j],j]=a
                b=z[ok[:,j],j]*dev.target_sd[j]
                v=dev.grid.iloc[val[ok[:,j],1]][["grid_id","block_2","block_4"]].copy();v["err"]=np.abs(a-b)
                res.append({"task":task,"excluded_role":excluded,"target":j,"model":"ridge","train":int(m[:,j].sum()),
                      "eval":int(ok[:,j].sum()),**summarize(v,"err")})
                joblib.dump(model,dest/f"{task}_{excluded}_component_{j}.joblib",compress=2)
            np.savez_compressed(dest/f"{task}_{excluded}_predictions.npz",origins=val,predicted=answer,
                                observed=np.where(ok,z*dev.target_sd,np.nan),mask=ok)
            print("H01_PANEL_2014_ROLE",task,excluded,len(tra),len(val),flush=True)
    pd.DataFrame(res).to_csv(dest/"results.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(res),
                "roles":["none","training","reference","evaluation"],"provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["event","panel"])
    {"event":event_robustness,"panel":panel_2014}[p.parse_args().command]()

