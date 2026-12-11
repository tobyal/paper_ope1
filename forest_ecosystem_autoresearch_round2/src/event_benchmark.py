"""Fold-isolated T1 benchmark on EVI/GPP event endpoints from V2."""
import argparse
from pathlib import Path
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .common import EMBARGO, OPENED, PRIOR, ROOT, parquet_atomic, provenance, save_json, split_registry
from .event_models import score
from .event_view import RESULT
from .hydro import END, START
from .sequence_baselines import fit_estimator
from .sequence_data import PACK

OUT=ROOT/"runs/F_event_extended"
FOLDS=("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2")
HOLD=("temporal","spatial","joint")
FAMILIES={"ridge":("ridge",),"GAM":("gam4","gam6"),"RF":("rf8","rf14"),
          "XGB":("xgb3","xgb6"),"MLP":("mlp128","mlp256")}
KEY=["hydro_event_id","grid_id","year","metric"]
PHASES=("pre","dry","post")
TARGETS=("dry_minus_pre_pair","post_pair","dry_minus_pre_nf","dry_minus_pre_pf")
HYDRO=("dry_pentads","speed_pp_per_pentad","duration_days","hydro_recovery_days",
       "first_minimum_percentile","first_minimum_soil_m3_m3","below20_deficit_percentile_days")
WX=("rootzone","temperature","vpd","precip","radiation")
FEATURES=[*HYDRO,"season_sin","season_cos","lat","lon","area_nf","area_pf","elevation_nf","elevation_pf",
          *[f"{phase}_{x}" for phase in ("predrought","event") for x in WX]]


def mean_exposure(wx,cal,g,a,b):
    offset=np.searchsorted(cal[:,2],a,side="right")
    last=np.searchsorted(cal[:,0],b); indices=offset[:,None]+np.arange(max(1,int(np.max(last-offset))))
    safe=np.minimum(indices,len(cal)-1)
    weight=np.maximum(0,np.minimum(cal[safe,2],b[:,None])-np.maximum(cal[safe,0],a[:,None]))
    v=np.asarray(wx[safe,g[:,None]])[:,:,[0,5,6,7,8]]
    v[:,:,3:5]/=np.maximum(1,cal[safe,2]-cal[safe,0])[:,:,None]
    valid=(weight>0)[:,:,None]&np.isfinite(v)
    ans=np.sum(np.where(valid,v,0)*weight[:,:,None],axis=1)
    quant=(valid*weight[:,:,None]).sum(axis=1)
    return np.divide(ans,quant,out=np.full(ans.shape,np.nan),where=quant>0)


def build():
    OUT.mkdir(parents=True,exist_ok=True)
    grid=split_registry()
    ids=pd.Index(grid.grid_id)
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    wx=np.load(PACK/"weather.npy",mmap_mode="r")
    st=np.load(PACK/"context.npy",mmap_mode="r")
    history=pd.read_parquet(PRIOR/"runs/completion_r03/tables/hydro_events_fixed.parquet",
            columns=["hydro_event_id","onset_idx","dry_idx","stop_idx","status",*HYDRO])
    assert history.hydro_event_id.is_unique
    totals=[]
    cc=[f"{p}_32_pair_{z}" for p in PHASES for z in ("mask","raw_mean","count")]
    for year in OPENED:
        folder=OUT/"cohort"/f"year={year}"
        to=folder/"examples.parquet"
        if not to.exists():
            src=RESULT/f"definition=r01/year={year}/events.parquet"
            f=pd.read_parquet(src,columns=["hydro_event_id","grid_id","year","metric","forest_type","drought_type",*cc])
            # Native V2 pair support flags are used as a common evaluation
            # eligibility rule only and never appear among predictors.
            a=f[f.forest_type.eq("natural")].drop(columns="forest_type")
            b=f[f.forest_type.eq("planted")][KEY+[f"{p}_32_pair_raw_mean" for p in PHASES]]
            a=a.merge(b,on=KEY,suffixes=("_nf","_pf"),validate="one_to_one")
            a=a[(a.dry_32_pair_count.ge(1)&a.pre_32_pair_count.ge(1))|a.post_32_pair_count.ge(1)].copy()
            a=a.merge(history.drop(columns="status"),on="hydro_event_id",validate="many_to_one")
            a=a.merge(grid[["grid_id","block_2","block_4","space_reserved","development_fold","region"]],
                      on="grid_id",validate="many_to_one")
            gg=ids.get_indexer(a.grid_id)
            assert (gg>=0).all()
            start=START[a.onset_idx]; stop=START[a.stop_idx]
            low=START[a.dry_idx]
            dow=(start-cal[(year-2003)*46,0])*2*np.pi/365.25
            context=st[year-2003,gg]
            a[["lat","lon","elevation_nf","elevation_pf","area_nf","area_pf"]]=context[:,:6]
            a["season_sin"]=np.sin(dow);a["season_cos"]=np.cos(dow)
            t=np.zeros((len(a),10))
            for k in range(0,len(a),8192):
                sl=slice(k,k+8192)
                t[sl,:5]=mean_exposure(wx,cal,gg[sl],start[sl]-32,start[sl])
                t[sl,5:]=mean_exposure(wx,cal,gg[sl],low[sl],stop[sl])
            a[[f"{p}_{x}" for p in ("predrought","event") for x in WX]]=t
            parquet_atomic(a,to)
            print("T1_EXT_COHORT",year,len(a),flush=True)
        totals.append(to)
    if not (OUT/"cohort_ready.json").exists():
        save_json(OUT/"cohort_ready.json",{"status":"PASS","years":list(OPENED),"files":[str(p.relative_to(ROOT)) for p in totals],"provenance":provenance([Path(__file__)])})
    return pd.concat([pd.read_parquet(f) for f in totals], ignore_index=True)


def roles(f,fold):
    years=f.year
    develop=~f.space_reserved
    if fold in ("dev_time_1","dev_time_2"):
        cut=2010 if fold.endswith("1") else 2012
        return develop&years.le(cut),develop&years.between(cut+1,cut+2),list(range(2003,cut+1))
    train=develop&years.le(2014)
    if fold.startswith("dev_space"):
        k=int(fold[-1])
        return train&f.development_fold.ne(k),train&f.development_fold.eq(k),list(range(2003,2015))
    test={"temporal":develop&years.ge(2017),"spatial":~develop&years.le(2014),"joint":~develop&years.ge(2017)}[fold]
    return train,test,list(range(2003,2015))


def baseline_reference(yrs,sites):
    e=np.load(PACK/"ecology.npy",mmap_mode="r")
    tot=np.zeros((46,4));cnt=np.zeros((46,4),dtype=np.int64)
    for year in yrs:
        a=e[(year-2003)*46:(year-2002)*46,sites]
        tot+=np.nansum(a,axis=1,dtype=np.float64)
        cnt+=np.isfinite(a).sum(axis=1)
    return np.divide(tot,cnt,out=np.full_like(tot,np.nan),where=cnt>0)


def outcomes(f,metric,ref):
    j=0 if metric=="evi" else 1
    scores={}
    powers=1<<np.arange(46,dtype=np.uint64)
    for p in PHASES:
        masks=(f[f"{p}_32_pair_mask"].to_numpy(dtype=np.uint64)[:,None]&powers)!=0
        den=masks.sum(axis=1)
        for name,k in (("nf",j),("pf",j+2)):
            climatology=np.divide(masks@ref[:,k],den,out=np.full(len(den),np.nan),where=den>0)
            scores[p+"_"+name]=f[f"{p}_32_pair_raw_mean_{name}"].to_numpy()-climatology
    a=scores["dry_nf"]-scores["pre_nf"]; b=scores["dry_pf"]-scores["pre_pf"]
    return dict(zip(TARGETS,[b-a,scores["post_pf"]-scores["post_nf"],a,b]))


def fit(name,X,y):
    if name.startswith("mlp"):
        width=int(name[3:])
        est=make_pipeline(StandardScaler(),MLPRegressor(hidden_layer_sizes=(width,width//2),random_state=42,
             max_iter=24,n_iter_no_change=25,learning_rate_init=.001,early_stopping=False,batch_size=256))
        mean=y.mean();scale=y.std()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always",ConvergenceWarning)
            est.fit(X,(y-mean)/scale)
        assert est[-1].n_iter_ >= 10
        print("T1_MLP_EPOCHS",width,est[-1].n_iter_,len(caught),flush=True)
        return est,mean,scale
    return fit_estimator(name,X,y,42),0.,1.


def stats(y,p,f,model,metric,target,fold):
    a=f.assign(value=y,prediction=p)
    rows=[]
    for label,x in [("national",a),*a.groupby("region",observed=True),*a.groupby("drought_type",observed=True)]:
        count=x.groupby("grid_id").grid_id.transform("size").to_numpy()
        w=1/count
        d=abs(x.prediction-x.value)-abs(x.value)
        m=np.average(d,weights=w)
        row=score(x.value.to_numpy(),x.prediction.to_numpy(),w)
        for block in (2,4):
            c=pd.Series(w*(d.to_numpy()-m)).groupby(x[f"block_{block}"].to_numpy()).sum().to_numpy()
            se=np.sqrt(len(c)/(len(c)-1)*np.sum(c*c))/w.sum() if len(c)>1 else np.nan
            row[f"blocks_{block}"]=len(c);row[f"delta_l95_{block}"]=m-1.96*se;row[f"delta_u95_{block}"]=m+1.96*se
        rows.append({"region_or_type":label,"task":"T1","model":model,"metric":metric,"endpoint":target,"fold":fold,
                     "n":len(x),"grids":x.grid_id.nunique(),"skill_zero":1-row["MAE"]/np.average(abs(x.value),weights=w),**row})
    return rows


def run(family):
    all_data=build()
    reg=split_registry()
    out=OUT/"fits"/family
    out.mkdir(parents=True,exist_ok=True)
    settings=FAMILIES[family]
    if (out/"receipt.json").exists():
        return
    develop=[]
    records=[]
    for metric in ("evi","gpp"):
        f=all_data[all_data.metric.eq(metric)].reset_index(drop=True)
        for fold in (*FOLDS,*HOLD):
            tr,te,yrs=roles(f,fold)
            assert not set(f.loc[tr,"year"]) & EMBARGO
            if fold.startswith("dev_space") or fold in ("spatial","joint"):
                assert not set(f.loc[tr,"block_2"]) & set(f.loc[te,"block_2"])
            ref=baseline_reference(yrs,np.flatnonzero(reg.grid_id.isin(f.loc[tr,"grid_id"])))
            ys=outcomes(f,metric,ref)
            raw=f[FEATURES].to_numpy(dtype=np.float32)
            for target,y in ys.items():
                result_file=out/f"{metric}_{target}_{fold}_metrics.csv"
                if result_file.exists():
                    old=pd.read_csv(result_file).to_dict("records")
                    records.extend(old);develop.extend(x for x in old if fold in FOLDS and x["region_or_type"]=="national")
                    continue
                a=np.flatnonzero(tr&np.isfinite(y)); b=np.flatnonzero(te&np.isfinite(y))
                assert len(a)>100 and len(b)>100, (metric,fold,target,len(a),len(b))
                rng=np.random.default_rng(42)
                a=a if len(a)<=30000 else np.sort(rng.choice(a,30000,replace=False))
                center=np.nanmedian(raw[a],axis=0)
                center=np.where(np.isfinite(center),center,0.)
                X=np.where(np.isfinite(raw[a]),raw[a],center)
                V=np.where(np.isfinite(raw[b]),raw[b],center)
                evaluate=settings
                if fold in HOLD:
                    q=pd.DataFrame(develop)
                    rankings=q[(q.metric==metric)&(q.endpoint==target)].groupby("model")["MAE"].mean()
                    assert len(rankings)==len(settings)
                    evaluate=[str(rankings.idxmin())]
                pred=f.iloc[b][KEY+["region","block_2","block_4","drought_type"]].copy()
                pred["actual"]=y[b]
                earned=[]
                for model in evaluate:
                    reuse=out/f"{metric}_{target}_temporal_{model}.joblib"
                    if fold in ("spatial","joint") and reuse.exists():
                        inv=joblib.load(reuse)
                        np.testing.assert_array_equal(center,inv["center"])
                        np.testing.assert_array_equal(ref,inv["seasonal_ref"])
                        m,mu,sd=inv["model"],inv["target_location"],inv["target_scale"]
                    else:
                        m,mu,sd=fit(model,X,y[a])
                    v=m.predict(V)*sd+mu
                    pred[model]=v
                    output=stats(y[b],v,f.iloc[b],model,metric,target,fold)
                    for row in output:
                        row["train_n"]=len(a)
                    earned+=output
                    joblib.dump({"model":m,"center":center,"target_location":mu,"target_scale":sd,"seasonal_ref":ref,
                                "features":FEATURES},out/f"{metric}_{target}_{fold}_{model}.joblib",compress=3)
                parquet_atomic(pred,out/f"{metric}_{target}_{fold}_predictions.parquet")
                pd.DataFrame(earned).to_csv(result_file,index=False)
                records.extend(earned);develop.extend(x for x in earned if fold in FOLDS and x["region_or_type"]=="national")
                print("T1_EXT_ACTUAL",family,metric,fold,target,len(a),len(b),flush=True)
    pd.DataFrame(records).to_csv(out/"metrics.csv",index=False)
    save_json(out/"receipt.json",{"status":"PASS","rows":len(records),"scope":"V2 native paired and paired-cohort forest-specific endpoints; five developments plus three opened transfers.",
         "model_family":family,"folds":list(FOLDS),"transfer_arms":list(HOLD),"outcomes":list(TARGETS),
         "normalization":"Train grids and legal years only for expected seasonal reference and feature medians; V2 QA mask defines common scored support.",
         "sealed_years_read":False,"provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("family",choices=[*FAMILIES,"build"])
    args=parser.parse_args()
    if args.family=="build":
        build()
    else:
        run(args.family)

