"""Prespecified nonlinear response curves, joint support, and held-out tree comparisons."""
import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import SplineTransformer, StandardScaler

from .common import OPENED, ROOT, parquet_atomic, provenance, save_json, split_registry
from .ecology_stats import DEST as PANEL
from .event_benchmark import OUT as T1, baseline_reference, outcomes
from .observation_resume import summarize
from .panel import V3
from .hydro import V1
from .sequence_baselines import fit_estimator

OUT=ROOT/"runs/D_resume"
FOLDS=("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2",
       "temporal","spatial","joint")
PANEL_VARS=["water","temperature","vpd","precip","past_water","latitude","longitude",
            "elevation","cover","stability","area","background_water","year","season_sin","season_cos"]
EVENT_VARS=PANEL_VARS+["speed","duration","dose","prior_dose"]
CONTRASTS={
    "water_atmosphere":("water","vpd"),"water_temperature":("water","temperature"),
    "history_background":("water","past_water"),"exposure_season":("water","season_sin"),
    "water_background":("water","background_water"),"speed_duration":("speed","duration"),
    "dose_history":("dose","prior_dose"),
}


def block_paths():
    g=split_registry()
    return g[["grid_id","block_4","latitude","longitude"]].copy()


def attrs(year):
    f=pd.read_parquet(V3/f"year={year}"/"panel.parquet",columns=["grid_id","forest_type","slot",
        "elevation_mean","prior_lc_1_share_of_valid_area","historical_stability_fraction","target_area_m2"],
        filters=[("slot","==",0)])
    f=f.drop(columns="slot").rename(columns={"elevation_mean":"elevation","prior_lc_1_share_of_valid_area":"cover",
                 "historical_stability_fraction":"stability","target_area_m2":"area"})
    assert not f.duplicated(["grid_id","forest_type"]).any()
    return f


def pick(df,cap,seed):
    if len(df)<=cap:
        return df
    r=np.random.default_rng(seed)
    ids=[]
    for _,q in df.groupby(["region","year"],observed=True):
        n=max(1,int(round(cap*len(q)/len(df))))
        ids.extend(r.choice(q.index,min(n,len(q)),replace=False))
    return df.loc[ids].copy()


def load_panel(metric,mode):
    rows=[]
    pair=mode=="pair"
    source="pair.parquet" if pair else "individual.parquet"
    meta=block_paths()
    for year in OPENED:
        f=pd.read_parquet(PANEL/f"year={year}"/source,columns=["grid_id","region","year","slot","forest","anomaly","block_2",
               "space_reserved","development_fold","phase","root_pct","weather_temp","weather_vpd","weather_precip","root_pct_lag_8"],
               filters=[("metric","==",metric),("cohort","==","individual")])
        f=f.dropna(subset=["anomaly","root_pct","weather_temp","weather_vpd","weather_precip"])
        f=(f if pair else pick(f,90000,year)).copy()
        a=attrs(year)
        if pair:
            a=a.groupby("grid_id",observed=True)[["elevation","cover","stability","area"]].mean().reset_index()
            f=f.merge(a,on="grid_id",how="left",validate="many_to_one")
        else:
            f=f.merge(a,left_on=["grid_id","forest"],right_on=["grid_id","forest_type"],how="left",validate="many_to_one")
        f["season_sin"]=np.sin(f.slot*2*np.pi/46)
        f["season_cos"]=np.cos(f.slot*2*np.pi/46)
        f["quarter"]=f.slot//12+1
        f=f.rename(columns={"anomaly":"response","root_pct":"water","weather_temp":"temperature","weather_vpd":"vpd",
                            "weather_precip":"precip","root_pct_lag_8":"past_water"})
        rows.append(f)
        print("D_PANEL_OBS",metric,mode,year,len(f),flush=True)
    combined=pd.concat(rows,ignore_index=True)
    return combined.merge(meta,on="grid_id",validate="many_to_one")


def load_event(metric,mode):
    grid=split_registry()
    files=sorted((T1/"cohort").rglob("examples.parquet"))
    assert len(files)==len(OPENED)
    data=[]
    for a in files:
        f=pd.read_parquet(a,filters=[("metric","==",metric)])
        year=int(f.year.iloc[0])
        h=pd.read_parquet(ROOT/"runs/B06_E03_recovery_and_legacy"/f"year={year}"/"recovery.parquet",
                          columns=["hydro_event_id","forest_type","metric","rootzone_prior_365d_deficit_pp_days","preceding_interval"])
        h=h[h.forest_type.eq("natural")].drop(columns="forest_type")
        f=f.merge(h,on=["hydro_event_id","metric"],validate="one_to_one")
        f["quarter"]=np.minimum(4,(f.dry_idx%73)//18+1)
        f["elevation"]=f[["elevation_nf","elevation_pf"]].mean(axis=1)
        f["area"]=f[["area_nf","area_pf"]].mean(axis=1)
        f["response_raw"]=(f.dry_32_pair_raw_mean_pf-f.dry_32_pair_raw_mean_nf)-(f.pre_32_pair_raw_mean_pf-f.pre_32_pair_raw_mean_nf)
        a=attrs(year)
        if mode=="pair":
            f["forest"]="pair"
            a=a.groupby("grid_id",observed=True)[["cover","stability"]].mean().reset_index()
            q=f.merge(a,on="grid_id",how="left",validate="many_to_one")
        else:
            copies=[]
            for forest,name in (("natural","nf"),("planted","pf")):
                copy=f.copy()
                copy["response_raw"]=copy[f"dry_32_pair_raw_mean_{name}"]-copy[f"pre_32_pair_raw_mean_{name}"]
                copy["forest"]=forest
                copy[["elevation","area"]]=copy[[f"elevation_{name}",f"area_{name}"]]
                a1=a[a.forest_type.eq(forest)][["grid_id","cover","stability"]]
                copies.append(copy.merge(a1,on="grid_id",how="left",validate="many_to_one"))
            q=pd.concat(copies,ignore_index=True)
        data.append(q)
    f=pd.concat(data,ignore_index=True)
    f=f.rename(columns={"lat":"latitude","lon":"longitude","first_minimum_percentile":"water","event_temperature":"temperature",
        "event_vpd":"vpd","event_precip":"precip","predrought_rootzone":"past_water","speed_pp_per_pentad":"speed",
        "duration_days":"duration","below20_deficit_percentile_days":"dose","rootzone_prior_365d_deficit_pp_days":"prior_dose"})
    return f


def background(f):
    grid=split_registry()
    ids=pd.Index(grid.grid_id)
    values=[]
    for y in range(1981,1991):
        z=pd.read_parquet(V1/f"year={y}"/"pentads.parquet",columns=["grid_id","rootzone"])
        mean=z.groupby("grid_id",sort=False).rootzone.mean().reindex(ids)
        values.append(mean.to_numpy())
    background=pd.Series(np.nanmean(values,axis=0),index=ids)
    f["background_water"]=f.grid_id.map(background)
    return f


def roles(f,fold):
    y=f.year; dev=~f.space_reserved
    if fold.startswith("dev_time"):
        cut=2010 if fold.endswith("1") else 2012
        return f[dev&y.le(cut)],f[dev&y.between(cut+1,cut+2)]
    if fold.startswith("dev_space"):
        cut=int(fold[-1])
        return f[dev&y.le(2014)&f.development_fold.ne(cut)],f[dev&y.le(2014)&f.development_fold.eq(cut)]
    test={"temporal":dev&y.ge(2017),"spatial":~dev&y.le(2014),"joint":~dev&y.ge(2017)}[fold]
    return f[dev&y.le(2014)],f[test]


def set_response(df,benchmark,metric,ref=None):
    if benchmark=="panel":
        return df[df.response.notna()].copy()
    v=outcomes(df,metric,ref)
    typ=df.forest.to_numpy()
    value=np.where(typ=="natural",v["dry_minus_pre_nf"],np.where(typ=="planted",v["dry_minus_pre_pf"],v["dry_minus_pre_pair"]))
    d=df.assign(response=value)
    return d[d.response.notna()].copy()


def fit_scope(bench,metric,mode):
    destination=OUT/bench/metric/mode
    destination.mkdir(parents=True,exist_ok=True)
    if (destination/"receipt.json").exists():
        return
    source=load_panel(metric,mode) if bench=="panel" else load_event(metric,mode)
    source=background(source)
    variables=PANEL_VARS if bench=="panel" else EVENT_VARS
    var_here=[x for x in ("water","vpd","temperature","precip","past_water","speed","duration","dose","prior_dose") if x in variables]
    errors=[];bins=[];curves=[];interactions=[];subgroups=[]
    for split in FOLDS:
        a,b=roles(source,split)
        ref=None
        if bench=="event":
            yrs=list(range(2003,int(a.year.max())+1))
            ref=baseline_reference(yrs,np.flatnonzero(split_registry().grid_id.isin(a.grid_id)))
        tr=set_response(a,bench,metric,ref);te=set_response(b,bench,metric,ref)
        tr=pick(tr,55000,27);te=pick(te,140000,34)
        if split.startswith("dev_space") or split in ("spatial","joint"):
            assert not set(tr.block_2)&set(te.block_2)
        d=tr[variables].median().fillna(0)
        X=tr[variables].fillna(d); V=te[variables].fillna(d)
        if mode=="individual":
            X=X.assign(is_planted=tr.forest.eq("planted").astype(float))
            V=V.assign(is_planted=te.forest.eq("planted").astype(float))
        y=tr.response.to_numpy()
        z=te.response.to_numpy()
        collection={}
        models={}
        if mode=="pair":
            settings=("rf8","rf14","xgb3","xgb6")
            if split in ("temporal","spatial","joint"):
                old=pd.DataFrame(errors)
                best=old[old.split.str.startswith("dev_")].groupby("model").mae.mean()
                settings=tuple(min(q,key=lambda m:best[m]) for q in [("rf8","rf14"),("xgb3","xgb6")])
            for m in settings:
                model=fit_estimator(m,X,y,42)
                collection[m]=model.predict(V)
                models[m]=model
        for knots in (4,6):
            spline=ColumnTransformer([("curve",SplineTransformer(n_knots=knots,degree=3,knots="uniform",include_bias=False),[v for v in var_here if X[v].nunique()>1])],
                                     remainder="passthrough")
            m=make_pipeline(spline,StandardScaler(),Ridge(alpha=30))
            m.fit(X,y)
            key=f"GAM_{knots}"
            collection[key]=m.predict(V);models[key]=m
        effects=[(l,r) for l,r in CONTRASTS.values() if l in X and r in X]
        if mode=="individual":
            effects+= [("is_planted",q) for q in ("water","speed","duration") if q in X]
        def interact(frame):
            q=frame.copy()
            for l,r in effects:
                q[l+"__"+r]=(frame[l]-d.get(l,0))*(frame[r]-d.get(r,0))
            return q
        interaction_model=make_pipeline(StandardScaler(),Ridge(alpha=30))
        interaction_model.fit(interact(X),y)
        collection["explicit_interactions"]=interaction_model.predict(interact(V))
        models["explicit_interactions"]=interaction_model
        artifact=te[["grid_id","year","region","block_2","block_4","forest","response"]].copy()
        for m,v in collection.items():
            artifact[m]=v
            mae=float(np.abs(v-z).mean())
            errors.append({"model":m,"split":split,"train":len(tr),"test":len(te),"mae":mae,"rmse":np.sqrt(np.square(v-z).mean()),
                           "sampled_full_test":len(te)==len(b),"grids":te.grid_id.nunique(),"blocks":te.block_2.nunique()})
            if split=="dev_time_2":
                joblib.dump({"model":models[m],"center":d,"columns":list(X)},destination/f"{m}.joblib",compress=3)
        parquet_atomic(artifact,destination/f"{split}_predictions.parquet")
        # Same contrasts on all folds. Cut points are always trained before
        # operating on the corresponding held-out fold.
        do_table=split in ("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2","temporal","spatial","joint")
        if do_table:
            for feature in var_here:
                edge=np.unique(tr[feature].quantile(np.arange(6)/5).dropna())
                if len(edge)<3:
                    continue
                q=te.assign(bin=pd.cut(te[feature],edge,include_lowest=True))
                for (b0,f0),a0 in q.groupby(["bin","forest"],observed=True):
                    bins.append({"split":split,"bin":str(b0),"feature":feature,"forest":f0,**summarize(a0,"response")})
                for key in ("GAM_4","GAM_6"):
                    zz0=X.median().to_frame().T
                    base=float(models[key].predict(zz0)[0])
                    for val in np.unique(tr[feature].quantile(np.linspace(.05,.95,11)).dropna()):
                        scenario=zz0.assign(**{feature:val})
                        curves.append({"split":split,"model":key,"feature":feature,"level":val,
                          "reference":float(zz0[feature].iloc[0]),"difference":float(models[key].predict(scenario)[0]-base)})
            for name,(x1,x2) in CONTRASTS.items():
                if x1 not in variables or x2 not in variables:
                    continue
                for model in ["explicit_interactions"]+([key for key in models if key.startswith(("rf","xgb"))] if split=="dev_time_2" else []):
                    for i,p0 in enumerate(np.unique(tr[x1].quantile((.2,.5,.8)).dropna())):
                        for j,p1 in enumerate(np.unique(tr[x2].quantile((.2,.5,.8)).dropna())):
                            sd=tr[[x1,x2]].std()*0.25
                            supported=te[te[x1].sub(p0).abs().le(sd[x1])&te[x2].sub(p1).abs().le(sd[x2])]
                            n0=supported.grid_id.nunique(); nb=supported.block_2.nunique()
                            middle=X.median().to_frame().T
                            ref=float(models[model].predict(interact(middle) if model=="explicit_interactions" else middle)[0])
                            variant=middle.assign(**{x1:p0,x2:p1})
                            response=float(models[model].predict(interact(variant) if model=="explicit_interactions" else variant)[0]-ref) if n0>=100 and nb>=10 else np.nan
                            interactions.append({"split":split,"type":name,"model":model,"first":x1,"second":x2,
                                   "level_1":p0,"level_2":p1,"n":len(supported),"grids":n0,"blocks":nb,"difference":response})
            for name in ("region","quarter","elevation","cover","area","stability","background_water"):
                if name not in te:
                    continue
                q=te
                if name not in ("region","quarter"):
                    edge=np.unique(tr[name].quantile([0,1/3,2/3,1]).dropna())
                    if len(edge)<3:
                        continue
                    q=te.assign(group=pd.cut(te[name],edge,include_lowest=True))
                    by="group"
                else:
                    by=name
                for g,s in q.groupby(by,observed=True):
                    subgroups.append({"split":split,"dimension":name,"group":str(g),**summarize(s,"response")})
        print("D_REAL_FOLDS",bench,metric,mode,split,len(tr),len(te),flush=True)
    for name,to in [("metrics",errors),("exposure_bins",bins),("gam_curves",curves),("joint_support",interactions),("heterogeneity",subgroups)]:
        pd.DataFrame(to).to_csv(destination/(name+".csv"),index=False)
    save_json(destination/"receipt.json",{"status":"PASS","rows":len(errors),"benchmark":bench,"metric":metric,"cohort":mode,
                "folds":list(FOLDS),"curve_rows":len(curves),"joint_support_rows":len(interactions),
                "sampling":"Panel individual and wide registry evaluations are stratified. Full-support model assessment is separate.",
                "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("benchmark",choices=["panel","event"]);p.add_argument("metric",choices=["evi","gpp"])
    p.add_argument("mode",choices=["pair","individual"])
    a=p.parse_args()
    fit_scope(a.benchmark,a.metric,a.mode)

