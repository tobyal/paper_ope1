"""T4 MPDD weather-only proxy and national common-sample evaluations."""
import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from .common import CFG, DERIVED, PRIOR, ROOT, day, parquet_atomic, provenance, save_json, split_registry
from .hydro import END, START, WIDTH, V1

DEST=DERIVED/"T4_MPDD_MONTHLY"
RUN=ROOT/"runs/T4"
FIELDS=("temperature_c","vpd_kpa","precipitation_mm","radiation_mj","dewpoint_k")
MODELS=("calendar","ridge","xgb3","xgb6","bigru")
DRAUGHT=("FD","SD")
SPLITS=("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2")


def make_monthly():
    DEST.mkdir(parents=True,exist_ok=True)
    if (DEST/"receipt.json").exists():
        return
    g=split_registry()
    dates=pd.date_range("1990-01-01","2021-01-01",freq="MS")
    first=day(dates[:-1]);last=day(dates[1:])
    overlap=lambda left,right: np.maximum(0,np.minimum(right[:,None],last)-np.maximum(left[:,None],first))
    shape=(len(first),len(g))
    climate=np.zeros((*shape,len(FIELDS)),np.float32)
    partial=np.zeros((*shape,len(FIELDS)),np.int16)
    for year in range(1990,2021):
        offset=(year-1981)*73
        i=np.arange(offset,offset+73)
        w=overlap(START[i],END[i]).astype(np.int16)
        chosen=w.any(axis=0)
        f=pd.read_parquet(V1/f"year={year}/pentads.parquet",columns=["grid_id","pentad","rootzone_percentile_fixed",*FIELDS])
        assert np.array_equal(f.grid_id.to_numpy()[::73],g.grid_id)
        assert np.array_equal(f.pentad.to_numpy()[:73],np.arange(1,74))
        for k,field in enumerate(FIELDS):
            a=f[field].to_numpy().reshape(len(g),73)
            valid=np.isfinite(a)
            x=np.where(valid,a,0)
            if field in ("precipitation_mm","radiation_mj"):
                x=x/WIDTH[i]
            climate[chosen,:,k]+=(x@w[:,chosen]).T
            partial[chosen,:,k]+=(valid.astype(np.int16)@w[:,chosen]).T
        if year==1990:
            support=np.zeros(shape,np.int16)
        rank=f.rootzone_percentile_fixed.to_numpy().reshape(len(g),73)
        support[chosen]+=(np.isfinite(rank).astype(np.int16)@w[:,chosen]).T
    width=last-first
    for k,field in enumerate(FIELDS):
        if field not in ("precipitation_mm","radiation_mj"):
            climate[:,:,k]/=width[:,None]
        climate[:,:,k]=np.where(partial[:,:,k]==width[:,None],climate[:,:,k],np.nan)
    # No calculated moisture, labels, or event-completion fields are retained in X.
    month=dates[:-1].month.to_numpy()-1
    sine=np.sin(2*np.pi*month/12);cosine=np.cos(2*np.pi*month/12)
    wx=np.concatenate([climate,np.broadcast_to(np.column_stack([sine,cosine])[:,None,:],(*shape,2))],axis=-1)
    e=pd.read_parquet(PRIOR/"runs/completion_r03/tables/hydro_events_fixed.parquet",
                      columns=["hydro_event_id","grid_id","status","drought_type","onset_idx","stop_idx"])
    e=e[e.status.eq("accepted")].copy()
    assert e.hydro_event_id.is_unique and e.drought_type.isin(DRAUGHT).all()
    pos=pd.Index(g.grid_id).get_indexer(e.grid_id)
    assert (pos>=0).all()
    a=START[e.onset_idx]; b=END[e.stop_idx-1]
    y=np.zeros((*shape,2),np.float32)
    for j,kind in enumerate(DRAUGHT):
        for m,(lo,hi) in enumerate(zip(first,last)):
            include=(e.drought_type.to_numpy()==kind)&(a<hi)&(b>lo)
            d=np.minimum(hi,b[include])-np.maximum(lo,a[include])
            y[m,:,j]=np.bincount(pos[include],d,minlength=len(g))*100/(hi-lo)
    assert y.sum(axis=-1).max()<=100.001
    y[support!=width[:,None]]=np.nan
    cov=[(int(d.year),int(d.month),int(np.isfinite(y[i,:,0]).sum()),
          int(((y[i,:,0]>0)&np.isfinite(y[i,:,0])).sum()),
          int(((y[i,:,1]>0)&np.isfinite(y[i,:,1])).sum())) for i,d in enumerate(dates[:-1])]
    pd.DataFrame(cov,columns=["year","month","complete_grid_months","positive_fd","positive_sd"]).to_csv(DEST/"coverage.csv",index=False)
    for label,value in {"weather":wx,"mpdd":y,"years":dates[:-1].year.to_numpy(),"months":month+1,
                        "latlng":g[["latitude","longitude"]].to_numpy(dtype=np.float32)}.items():
        np.save(DEST/f"{label}.npy",value,allow_pickle=False)
    n=int(np.isfinite(y[:,:,0]).sum())
    assert n>0
    save_json(DEST/"receipt.json",{"status":"PASS","rows":n,"grid_months":int(np.prod(shape)),
        "weather_fields":list(FIELDS)+["calendar_sine","calendar_cosine"],
        "target":"Percentage of actual month days in accepted classified event, including intensification until recovery pentad begins, one target per grid-month (no forest duplication).",
        "weather_monthly_overlap":"Mean variables use actual days of pentad overlap. Totals allocate partial pentads proportionally; no fabricated daily values.",
        "reference":CFG["water"]["reference_fixed"],"source":"Frozen V1 and audited R01 fixed hydro ledger",
        "provenance":provenance([Path(__file__)])})
    print("T4_MPDD_READY",n,flush=True)


def load_data():
    values=[np.load(DEST/f"{x}.npy",mmap_mode="r") for x in ("weather","mpdd","years","months","latlng")]
    wx,y,years,months,static=values
    has_day=np.isfinite(wx).all(axis=2)
    ready=np.zeros_like(has_day)
    for t in range(11,len(wx)):
        ready[t]=has_day[t-11:t+1].all(axis=0)&np.isfinite(y[t]).all(axis=1)
    return wx,y,years,months,static,ready,split_registry()


def idxs(split,years,grid,ready):
    space=~grid.space_reserved.to_numpy()
    t=(years>=2003)&(years<=2014)
    if split.startswith("dev_time"):
        f=next(d for d in CFG["splits"]["temporal_development"] if d["id"]==split)
        a,b=f["train"];c,d=f["validation"]
        train=(years>=a)&(years<=b);valid=(years>=c)&(years<=d)
        return [np.stack(np.nonzero(ready&yr[:,None]&space),axis=1) for yr in (train,valid)]
    if split.startswith("dev_space"):
        fold=int(split[-1])
        masks=[space&grid.development_fold.ne(fold).to_numpy(),space&grid.development_fold.eq(fold).to_numpy()]
        return [np.stack(np.nonzero(ready&t[:,None]&m),axis=1) for m in masks]
    transfer=(years>=2017)&(years<=2020)
    choices={"temporal":(transfer,space),"spatial":(t,~space),"joint":(transfer,~space)}
    te,s=choices[split]
    return np.stack(np.nonzero(ready&t[:,None]&space),axis=1),np.stack(np.nonzero(ready&te[:,None]&s),axis=1)


def seq(wx,static,targets):
    t,g=targets.T
    return np.asarray(wx[t[:,None]-np.arange(11,-1,-1),g[:,None]],np.float32),np.asarray(static[g],np.float32)


def flat(wx,static,targets):
    s,b=seq(wx,static,targets)
    return np.concatenate((b,s[:,-1],s[:,-2],s[:,-4:].mean(axis=1),s[:,-7:].mean(axis=1),s.mean(axis=1)),axis=1)


def sample(ids,cap,rng,years,grid):
    if not cap or len(ids)<=cap:
        return ids
    a=pd.DataFrame({"i":np.arange(len(ids)),"region":grid.region.to_numpy()[ids[:,1]],"year":years[ids[:,0]]})
    selected=[]
    for _,df in a.groupby(["year","region"],sort=True):
        n=max(1,int(cap*len(df)/len(ids)))
        selected.append(rng.choice(df.i.to_numpy(),size=n,replace=False))
    return ids[np.sort(np.concatenate(selected))]


def metrics(f):
    entries=[]
    for kind in DRAUGHT:
        for scope,groups in (("national",[("All",f)]),("region",f.groupby("region")),
                             ("season",f.groupby("quarter")),("hydro_tail",f.groupby("tail_"+kind))):
            for cat,b in groups:
                y=b["obs_"+kind].to_numpy();p=b["est_"+kind].to_numpy()
                p0=b["calendar_"+kind].to_numpy()
                if len(y)<2:
                    continue
                err=p-y
                var=np.sum((y-y.mean())**2)
                diff=np.abs(err)-np.abs(p0-y)
                cluster=pd.Series(diff-diff.mean()).groupby(b.block_2.to_numpy()).sum()
                nc=len(cluster)
                se=float(np.sqrt(np.square(cluster).sum()*nc/(nc-1))/len(y)) if nc>1 else np.nan
                entries.append({"drought_type":kind,"scope":scope,"stratum":cat,"n":len(y),
                  "grids":b.grid_id.nunique(),"blocks":nc,"mae_pp":np.abs(err).mean(),
                  "rmse_pp":np.sqrt(np.square(err).mean()),"bias_pp":err.mean(),
                  "r2":1-np.square(err).sum()/var if var>0 else np.nan,
                  "correlation":np.corrcoef(y,p)[0,1] if var>0 and np.ptp(p)>0 else np.nan,
                  "skill_vs_calendar_mae":1-np.abs(err).mean()/np.abs(p0-y).mean() if np.abs(p0-y).mean()>0 else np.nan,
                  "paired_delta_mae_pp":diff.mean(),"paired_delta_lower":diff.mean()-1.96*se,"paired_delta_upper":diff.mean()+1.96*se})
    return pd.DataFrame(entries)


def fit(args):
    wx,y,years,months,static,ready,grid=load_data()
    train,test=idxs(args.split,years,grid,ready)
    t,g=train.T
    # Training-only monthly climatology, common to every model and comparator.
    climatology=np.stack([y[t[months[t]==m],g[months[t]==m]].mean(axis=0) for m in range(1,13)])
    tail=np.quantile(y[t,g],.90,axis=0)
    assert np.isfinite(climatology).all()
    selected=sample(train,args.train_cap,np.random.default_rng(args.seed),years,grid)
    t,g=selected.T
    variant=args.model if args.model!="bigru" or args.bigru_layers==2 else f"bigru{args.bigru_layers}"
    dest=RUN/f"{variant}_{args.split}_s{args.seed}"
    dest.mkdir(parents=True,exist_ok=True)
    if (dest/"receipt.json").exists():
        return
    models=[]
    if args.model in ("ridge","xgb3","xgb6"):
        X=flat(wx,static,selected)
        normal=StandardScaler().fit(X)
        X=normal.transform(X).astype(np.float32)
        if args.model.startswith("xgb"):
            from xgboost import XGBRegressor
        for j in range(2):
            m=Ridge(alpha=10) if args.model=="ridge" else XGBRegressor(max_depth=int(args.model[-1]),
                   n_estimators=100,learning_rate=.08,tree_method="hist",random_state=args.seed,n_jobs=3,
                   subsample=.85,colsample_bytree=.85)
            m.fit(X,y[t,g,j])
            models.append(m)
        joblib.dump({"transform":normal,"models":models,"climatology":climatology},dest/"parameters.joblib")
    elif args.model=="bigru":
        from .mpdd_attention import fit_attention
        predict=fit_attention(wx,static,y,selected,test,args,dest)
    else:
        np.save(dest/"parameters.npy",climatology,allow_pickle=False)
    buffers=[]
    for ids in np.array_split(test,max(1,int(np.ceil(len(test)/50_000)))):
        ti,gi=ids.T;obs=y[ti,gi]
        base=climatology[months[ti]-1]
        if args.model in ("ridge","xgb3","xgb6"):
            x=normal.transform(flat(wx,static,ids)).astype(np.float32)
            value=np.column_stack([m.predict(x) for m in models])
            value=np.clip(value,0,100)
        else:
            value=predict(ids) if args.model=="bigru" else base
        p=grid.iloc[gi][["grid_id","region","block_2"]].reset_index(drop=True)
        p["year"]=years[ti];p["month"]=months[ti];p["quarter"]=(months[ti]-1)//3+1
        for j,kind in enumerate(DRAUGHT):
            p["obs_"+kind]=obs[:,j];p["est_"+kind]=value[:,j];p["calendar_"+kind]=base[:,j]
            p["tail_"+kind]=np.where(obs[:,j]>tail[j],"above_train_q90","at_or_below_train_q90")
        buffers.append(p)
    out=pd.concat(buffers,ignore_index=True)
    assert not out.duplicated(["grid_id","year","month"]).any() and np.isfinite(out[["est_FD","est_SD"]]).all().all()
    parquet_atomic(out,dest/"predictions.parquet")
    tab=metrics(out)
    tab.to_csv(dest/"metrics.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","scope":"one T4 model and split","train_rows":len(selected),
        "eligible_training":len(train),"comparison_cap":args.train_cap,"eligible_targets":len(out),
        "model":variant,"split":args.split,"seed":args.seed,"inputs":"current/prior monthly weather, seasonal calendar, static lat/lon",
        "fit_positive_tail_pp":dict(zip(DRAUGHT,tail.tolist())),"embargoed_ecology_read":False,
        "provenance":provenance([Path(__file__)])})
    print("T4_COMPLETE",args.model,args.split,len(selected),len(out),flush=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["pack","fit"])
    p.add_argument("--split",choices=[*SPLITS,"temporal","spatial","joint"],default="dev_time_2")
    p.add_argument("--model",choices=MODELS,default="ridge")
    p.add_argument("--train-cap",type=int,default=160000)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--device",default="cpu")
    p.add_argument("--bigru-layers",choices=[2,4],type=int,default=2)
    args=p.parse_args()
    if args.command=="pack":
        make_monthly()
    else:
        fit(args)


if __name__=="__main__":
    main()

