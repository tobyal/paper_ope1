"""Observation weights, orthogonal scores, and matched prior-drought contrasts."""
import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge


from .common import OPENED, ROOT, parquet_atomic, provenance, save_json, split_registry
from .cross_grid import COV, RUN as MATCH, cohort
from .ecology_stats import DEST as PANEL
from .event_benchmark import OUT as T1
from .observation_resume import summarize

OUT=ROOT/"runs/condition_resume"


def write(name,records,scope):
    out=OUT/name
    out.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(records).to_csv(out/"results.csv",index=False)
    assert len(records)>0
    save_json(out/"receipt.json",{"status":"PASS","rows":len(records),"scope":scope,
                                "provenance":provenance([Path(__file__)])})
    print("ROUND2_CONDITIONAL",name,len(records),flush=True)


def score_compare(p,type_col,val,weight):
    a=p.dropna(subset=[val,weight]).copy()
    a=a[a[weight].gt(0)]
    y=a[val].to_numpy()
    w=a[weight].to_numpy()
    r=a[type_col].eq("planted").to_numpy()
    if min(r.sum(),(~r).sum())==0:
        return {"n":len(a),"difference":np.nan,"grids":a.grid_id.nunique()}
    wn=w*(~r);wp=w*r
    yp=np.average(y,weights=wp);yn=np.average(y,weights=wn)
    out={"n":len(a),"grids":a.grid_id.nunique(),"difference":yp-yn,
        "ess_pf":wp.sum()**2/np.sum(wp**2),"ess_nf":wn.sum()**2/np.sum(wn**2)}
    for s in (2,4):
        z=a[[f"block_{s}"]].assign(yp=wp*y,yn=wn*y,wp=wp,wn=wn).groupby(f"block_{s}",observed=True)[["yp","yn","wp","wn"]].sum()
        ar=z.to_numpy(); nb=len(ar)
        out[f"blocks_{s}"]=nb
        if nb>=10 and out["grids"]>=100:
            idx=np.random.default_rng(428+s).integers(nb,size=(1500,nb))
            b=ar[idx].sum(axis=1)
            ok=(b[:,2:]>0).all(axis=1)
            ci=np.quantile(b[ok,0]/b[ok,2]-b[ok,1]/b[ok,3],[.025,.975])
            out.update({f"lower_{s}":ci[0],f"upper_{s}":ci[1]})
    return out


def cross_grid():
    result=[];ortho=[];distance=[]
    bg=cohort()
    for d in (70,80):
        for k in (1,5):
            f=pd.read_parquet(MATCH/f"dominance_{d}_K{k}.parquet")
            assert f.groupby("pf_id").size().eq(k).all()
            zone=f.merge(bg[["grid_id","region"]],left_on="pf_id",right_on="grid_id",validate="many_to_one")
            for area,z in [("all",zone),*zone.groupby("region",observed=True)]:
                rep=z.nf_id.value_counts()
                distance.append({"dominance":d,"K":k,"region":area,"matches":len(z),
                       "nf_unique":len(rep),"pf_unique":z.pf_id.nunique(),"nf_max_reuse":rep.max(),
                       "max_elevation_diff":z.elevation_difference_m.max(),"distance_km_med":z.distance_km.median(),
                       "max_distance_km":z.distance_km.max(),"standardized_distance_q90":z.standardized_distance.quantile(.9)})
    write("C02_design_support",distance,"Measured retained distance and donor reuse for both prescribed dominance thresholds and K values.")
    cols=["grid_id","year","slot","metric","forest","region","block_2","anomaly","phase","root_pct"]
    sources=[pd.read_parquet(PANEL/f"year={year}"/"individual.parquet",columns=cols) for year in (2003,2004,2005)]
    p=pd.concat(sources,ignore_index=True)
    g=split_registry()[["grid_id","block_4"]]
    for d in (70,80):
        for method in ("logit","tree"):
            prop=pd.read_parquet(MATCH/f"dominance_{d}_{method}.parquet")
            x=p.merge(prop[["grid_id","type","overlap_weight","support","propensity","development_fold"]],
                      left_on=["grid_id","forest"],right_on=["grid_id","type"],validate="many_to_one")
            x=x.merge(g,on="grid_id",validate="many_to_one")
            # Same grids can reappear in seasons; normalize by their observed count.
            x["season"]=(x.slot//12+1).clip(upper=4)
            for metric,data in x.groupby("metric",observed=True):
                for q,r in [("all",data),*data.groupby("season",observed=True)]:
                    for label,f in (("unadjusted",r),("overlap_outcomes",r[r.support])):
                        f=f.dropna(subset=["anomaly"]).copy()
                        count=f.groupby("grid_id").grid_id.transform("size")
                        f["w"]=1/count if label=="unadjusted" else f.overlap_weight/count
                        result.append({"dominance":d,"method":method,"subset":label,"metric":metric,"season":q,
                                       **score_compare(f,"type","anomaly","w")})
                if method=="tree":
                    agg=data[data.support].groupby("grid_id",observed=True).anomaly.mean().reset_index()
                    agg=agg.merge(bg[["grid_id","block_2","block_4",*COV]],on="grid_id",validate="one_to_one")
                    agg=agg.merge(prop[["grid_id","development_fold","type","propensity"]],
                                  on="grid_id",validate="one_to_one").dropna(subset=["anomaly",*COV])
                    for method_y in ("ridge","trees"):
                        ortho.extend(orthogonal(agg,"anomaly",None,COV,method_y,metric,f"cross_grid_{d}"))
    write("C04_ecological_overlap",result,"Same pre-period cross-fitted logit/tree weights as hydrology, applied to 2003–2005 native anomalies. Seasonal subset may shift support.")
    write("G02_cross_grid_ecology",ortho,"Ecological grid outcomes with cross-fitted nuisance predictions. Orthogonal contrasts are descriptive.")


def orthogonal(data,y_name,x_name,columns,method,metric,context):
    data=data.copy().reset_index(drop=True)
    y=data[y_name].to_numpy()
    t=data.type.eq("planted").to_numpy(float) if x_name is None else data[x_name].to_numpy()
    yhat=np.full(len(data),np.nan)
    that=data.propensity.to_numpy().copy() if x_name is None else np.full(len(data),np.nan)
    for fold in (0,1,2):
        tr=data.development_fold.ne(fold);te=~tr
        assert not set(data.loc[tr,"block_2"])&set(data.loc[te,"block_2"])
        if method=="ridge":
            center=data.loc[tr,columns].mean();std=data.loc[tr,columns].std().clip(lower=1e-6)
            X=(data[columns]-center)/std
            learner=lambda:Ridge(alpha=20)
        else:
            X=data[columns]
            learner=lambda:HistGradientBoostingRegressor(max_iter=70,max_leaf_nodes=16,min_samples_leaf=60,random_state=42)
        yhat[te]=learner().fit(X[tr],y[tr]).predict(X[te])
        if x_name is not None:
            that[te]=learner().fit(X[tr],t[tr]).predict(X[te])
    assert np.isfinite(yhat).all() and np.isfinite(that).all()
    res_y=y-yhat;res_t=t-that
    fitted=np.dot(res_y,res_t)/np.dot(res_t,res_t)
    out={"context":context,"metric":metric,"nuisance":method,"n":len(y),"grids":data.grid_id.nunique(),
        "conditional_slope":fitted,"residual_treatment_var":np.mean(res_t**2),"held_folds":3}
    for b in (2,4):
        groups=data.assign(ry=res_y*res_t,rt=res_t**2).groupby(f"block_{b}",observed=True)[["ry","rt"]].sum().to_numpy()
        n=len(groups)
        select=np.random.default_rng(312+b).integers(n,size=(1500,n))
        zz=groups[select].sum(axis=1)
        ci=np.quantile(zz[:,0]/zz[:,1],[.025,.975])
        out.update({f"n_blocks_{b}":n,f"lower_{b}":ci[0],f"upper_{b}":ci[1]})
    path=OUT/"orthogonal_scores"/f"{context}_{metric}_{method}.parquet"
    keep=data[["grid_id","block_2","block_4","development_fold"]].assign(actual_y=y,actual_treatment=t,
                 nuisance_y=yhat,nuisance_treatment=that,regression_score=(res_y-fitted*res_t)*res_t)
    parquet_atomic(keep,path)
    return [out]


def same_grid():
    outputs=[]
    for metric in ("evi","gpp"):
        collect=[]
        columns=["grid_id","block_2","development_fold","cohort","anomaly","metric","slot","root_deficit_pp","weather_temp",
                 "weather_vpd","weather_precip","root_pct_lag_1","root_pct_lag_2","root_pct_lag_4","root_pct_lag_8"]
        control=["season_sin","season_cos","year","weather_temp","weather_vpd","weather_precip",
                 "root_pct_lag_1","root_pct_lag_2","root_pct_lag_4","root_pct_lag_8"]
        for year in range(2003,2015):
            path=PANEL/f"year={year}"/"pair.parquet"
            y=pd.read_parquet(path,columns=columns,filters=[("metric","==",metric),("cohort","==","individual"),("space_reserved","==",False)])
            y["year"]=year
            y["season_sin"]=np.sin(y.slot*2*np.pi/46)
            y["season_cos"]=np.cos(y.slot*2*np.pi/46)
            y=y.dropna(subset=["anomaly","root_deficit_pp",*control])
            collect.append(y)
        q=pd.concat(collect,ignore_index=True)
        meas=["anomaly","root_deficit_pp",*control]
        # Remove grid means before model fitting. These are retrospective
        # within-grid moments, never used as prospective forecast features.
        columns0=[x for x in meas if x!="year"]
        q[columns0]=q[columns0]-q.groupby("grid_id",observed=True)[columns0].transform("mean")
        rng=np.random.default_rng(918)
        row=[]
        for _,p in q.groupby("development_fold",observed=True):
            row.extend(rng.choice(p.index,size=min(90000,len(p)),replace=False))
        x=q.loc[row].merge(split_registry()[["grid_id","block_4"]],on="grid_id",validate="many_to_one")
        for method in ("ridge","trees"):
            outputs.extend(orthogonal(x,"anomaly","root_deficit_pp",control,method,metric,"within_grid_demeaned"))
    write("G02_same_grid_ecology",outputs,"Retrospective within-grid anomaly difference and rootzone deficit. Grouped nuisance folds, 2°/4° bootstrap, no causal treatment claim.")


def repeated():
    main=[]
    for year in OPENED:
        h=pd.read_parquet(T1/"cohort"/f"year={year}"/"examples.parquet",columns=[
            "hydro_event_id","grid_id","metric","region","block_2","block_4","drought_type",
            "below20_deficit_percentile_days","event_temperature","event_vpd","predrought_precip",
            "season_sin","season_cos","space_reserved"])
        reg=ROOT/"runs/B06_E03_recovery_and_legacy"/f"year={year}"/"recovery.parquet"
        z=pd.read_parquet(reg,columns=[
                  "hydro_event_id","forest_type","metric","preceding_interval","previous_completed_events_365d",
                  "rootzone_prior_365d_deficit_pp_days","post_32_median_anomaly","post_64_median_anomaly","dry_32_median_anomaly"])
        t=pd.read_parquet(ROOT/"data_derived/A05_prior_exposures"/f"year={year}"/"prior_disturbance.parquet",
               columns=["hydro_event_id","forest_type","prior_loss_fraction","prior_jun_sep_fire_monthly_fraction_sum"])
        z=z.merge(t,on=["hydro_event_id","forest_type"],how="left",validate="many_to_one")
        z=z[z.forest_type.eq("planted")].merge(z[z.forest_type.eq("natural")],on=["hydro_event_id","metric"],
                   suffixes=("_pf","_nf"),validate="one_to_one")
        z=z.merge(h,on=["hydro_event_id","metric"],validate="one_to_one")
        for endpoint in ("post_32","post_64","dry_32"):
            z[endpoint]=z[endpoint+"_median_anomaly_pf"]-z[endpoint+"_median_anomaly_nf"]
        z["age_group"]=z.preceding_interval_pf
        rank=z["below20_deficit_percentile_days"]
        z["dose_bin"]=pd.cut(rank,[-1,100,300,600,np.inf],labels=["0–100","101–300","301–600","600+"])
        z["prior_loss_diff"]=z.prior_loss_fraction_pf-z.prior_loss_fraction_nf
        z["prior_fire_diff"]=z.prior_jun_sep_fire_monthly_fraction_sum_pf-z.prior_jun_sep_fire_monthly_fraction_sum_nf
        z["prior_loss_unknown"]=z.prior_loss_diff.isna().astype(float)
        z["prior_fire_unknown"]=z.prior_fire_diff.isna().astype(float)
        z["year"]=year
        main.append(z[["grid_id","block_2","block_4","metric","region","drought_type","space_reserved","age_group",
                       "dose_bin","below20_deficit_percentile_days","event_temperature","event_vpd","predrought_precip",
                       "season_sin","season_cos","year","rootzone_prior_365d_deficit_pp_days_pf","prior_loss_diff",
                       "prior_fire_diff","prior_loss_unknown","prior_fire_unknown","post_32","post_64","dry_32"]])
        print("E03_DOSE_MATCH_INPUT",year,len(z),flush=True)
    f=pd.concat(main,ignore_index=True)
    outcomes=[]
    for (metric,t,dose),s in f.groupby(["metric","drought_type","dose_bin"],observed=True):
        for endpoint in ("dry_32","post_32","post_64"):
            reference=s[s.age_group.eq(">180")].copy()
            reference=reference.dropna(subset=[endpoint])
            if len(reference)<100:
                continue
            features=["below20_deficit_percentile_days","event_temperature","event_vpd","predrought_precip","season_sin","season_cos",
                       "rootzone_prior_365d_deficit_pp_days_pf","prior_loss_diff","prior_fire_diff","prior_loss_unknown","prior_fire_unknown","year"]
            for arm,h in [("development",s[~s.space_reserved&s.year.le(2014)]),
                          ("opened_temporal",s[~s.space_reserved&s.year.ge(2017)]),
                          ("opened_spatial",s[s.space_reserved&s.year.le(2014)]),
                          ("opened_joint",s[s.space_reserved&s.year.ge(2017)])]:
                train=reference.loc[~reference.space_reserved&reference.year.le(2014)].copy()
                if len(train)<100 or h.empty:
                    continue
                med=train[features].median().fillna(0.)
                scale=train[features].fillna(med).std().clip(lower=1e-6)
                design=(train[features].fillna(med)-med)/scale
                fit=Ridge(alpha=20).fit(design,train[endpoint])
                h=h.dropna(subset=[endpoint]).copy()
                if h.empty:
                    continue
                h["adjusted"]=h[endpoint]-fit.predict((h[features].fillna(med)-med)/scale)
                # Same chosen climate/dose grid, sorted common history stratum.
                for label,group in h.groupby("age_group",observed=True):
                    result=summarize(group,"adjusted")
                    outcomes.append({"metric":metric,"type":t,"dose":str(dose),"endpoint":endpoint,"split":arm,"age_group":label,**result})
    write("E03_matched_current_dose",outcomes,"Dose bands followed by development-only nuisance adjustment, stratified held-outs and explicitly flagged unknown antecedent disturbance. Observed history associations only.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["cross","same","repeated"])
    {"cross":cross_grid,"same":same_grid,"repeated":repeated}[p.parse_args().command]()

