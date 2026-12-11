"""Cross-grid hydrological contrast with nearest neighbours and overlap weights."""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import BallTree
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .common import BASE, DERIVED, ROOT, parquet_atomic, provenance, save_json, split_registry
from .mpdd import DEST as MONTHLY

RUN=ROOT/"runs/cross_grid_hydro"
COV=["temp_background","vpd_background","precip_annual","radiation_annual","dewpoint_background",
     "warm_winter_temp_delta","elevation_mean","slope_mean","mapped_forest_fraction","latitude","longitude"]
RESULTS=["fd_mpdd","sd_mpdd"]


def cohort():
    g=split_registry()
    attr_files=list((BASE/"forest_grid_attributes").rglob("*.parquet"))
    idcols=["grid_id","forest_map_year","natural_eligible","planted_eligible","mapped_forest_fraction",
            "natural_share_of_mapped_forest","planted_share_of_mapped_forest"]
    a=pd.concat([pd.read_parquet(p,columns=idcols) for p in attr_files],ignore_index=True)
    g=g.merge(a[a.forest_map_year.eq(2000)],on="grid_id",validate="one_to_one")
    assert len(g)==31837
    g=g.set_index("grid_id").reindex(split_registry().grid_id).reset_index()
    terrain=pd.read_parquet(BASE/"forest_annual_attributes/terrain/forest_map_year=2000/terrain.parquet",
                         columns=["grid_id","forest_type","elevation_mean","slope_mean",
                                  "elevation_valid_fraction","slope_valid_fraction"])
    g["type"]=np.where(g.planted_share_of_mapped_forest.ge(.5),"planted","natural")
    g=g.merge(terrain,left_on=["grid_id","type"],right_on=["grid_id","forest_type"],
              how="left",validate="one_to_one")
    g.loc[g.elevation_valid_fraction.lt(.5),"elevation_mean"]=np.nan
    g.loc[g.slope_valid_fraction.lt(.5),"slope_mean"]=np.nan
    wx=np.load(MONTHLY/"weather.npy",mmap_mode="r");y=np.load(MONTHLY/"mpdd.npy",mmap_mode="r")
    years=np.load(MONTHLY/"years.npy"); months=np.load(MONTHLY/"months.npy")
    hist=(years>=1991)&(years<=2000)
    # Temperature, VPD, radiation, precipitation and dewpoint are the only
    # climate features. Outcome support and values never enter the distances.
    a=wx[hist,:,:5]
    valid=np.isfinite(a).all(axis=(0,2))
    means=np.where(valid[:,None],a.mean(axis=0),np.nan)
    d=np.where(valid,a[np.isin(months[hist],[6,7,8]),:,0].mean(axis=0)-a[np.isin(months[hist],[12,1,2]),:,0].mean(axis=0),np.nan)
    g[["temp_background","vpd_background","precip_annual","radiation_annual","dewpoint_background"]]=means*[1,1,12,12,1]
    g["warm_winter_temp_delta"]=d
    target=y[(years>=2001)&(years<=2005)]
    legal=np.isfinite(target).all(axis=(0,2))
    g[RESULTS]=np.where(legal[:,None],target.mean(axis=0),np.nan)
    return g


def smd(f,weight,scope,method):
    out=[]
    for col in COV:
        groups=[]
        for label in ("natural","planted"):
            take=f.type.eq(label).to_numpy()
            v=f.loc[take,col].to_numpy();w=weight[take]
            m=np.average(v,weights=w);variance=np.average((v-m)**2,weights=w)
            groups.append((m,variance,len(v),w.sum()**2/np.dot(w,w)))
        n,p=groups
        base=np.sqrt((n[1]+p[1])/2)
        out.append({"scope":scope,"method":method,"covariate":col,"nf_mean":n[0],"pf_mean":p[0],
                    "SMD":(p[0]-n[0])/base if base>0 else 0,"nf_unique":n[2],"pf_unique":p[2],
                    "nf_ESS":n[3],"pf_ESS":p[3]})
    return out


def match(f,k,settings):
    p=f[f.type.eq("planted")].reset_index(drop=True)
    n=f[f.type.eq("natural")].reset_index(drop=True)
    scale=StandardScaler().fit(f[COV])
    a=scale.transform(p[COV]);b=scale.transform(n[COV])
    nloc=np.radians(n[["latitude","longitude"]].to_numpy())
    ploc=np.radians(p[["latitude","longitude"]].to_numpy())
    tree=BallTree(nloc,metric="haversine")
    inds,ds=tree.query_radius(ploc,r=settings["radius_km"]/6371,return_distance=True,sort_results=True)
    items=[]
    for i,(near,dist) in enumerate(zip(inds,ds)):
        if not len(near):
            continue
        cand=np.abs(a[i]-b[near])
        elev=np.abs(p.elevation_mean.iloc[i]-n.elevation_mean.to_numpy()[near])
        include=(elev<=settings["elevation_m"])&(cand[:,:8]<=settings["component_sigma"]).all(axis=1)
        near=near[include];dist=dist[include]
        z=np.sqrt(np.square(cand[include]).mean(axis=1))
        keep=np.argsort(z,kind="stable")[:k]
        if len(keep)<k:
            continue
        for j in keep:
            i_n=near[j]
            items.append((p.grid_id.iloc[i],n.grid_id.iloc[i_n],z[j],dist[j]*6371,
                          abs(p.elevation_mean.iloc[i]-n.elevation_mean.iloc[i_n]),1/k))
    m=pd.DataFrame(items,columns=["pf_id","nf_id","standardized_distance","distance_km","elevation_difference_m","weight"])
    assert not m.empty
    weights=pd.concat([m.groupby("pf_id").weight.sum(),m.groupby("nf_id").weight.sum()])
    assert weights.index.is_unique
    out=f.loc[f.grid_id.isin(weights.index)].copy()
    w=out.grid_id.map(weights).to_numpy()
    return m,out,w


def crossfit(f,kind):
    types=f.type.eq("planted").to_numpy(int)
    prediction=np.full(len(f),np.nan)
    models={}
    for i in range(3):
        val=f.development_fold.eq(i).to_numpy()
        fit=~val
        assert not set(f.block_2[val])&set(f.block_2[fit])
        model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000)) if kind=="logit" else (
            HistGradientBoostingClassifier(max_iter=90,max_leaf_nodes=12,l2_regularization=3,random_state=42))
        model.fit(f.loc[fit,COV],types[fit])
        prediction[val]=model.predict_proba(f.loc[val,COV])[:,1]
        models[i]=model
    assert np.isfinite(prediction).all()
    a=np.quantile(prediction[types==0],[.01,.99]);b=np.quantile(prediction[types==1],[.01,.99])
    in_common=np.maximum(a[0],b[0])<=prediction
    in_common&=prediction<=np.minimum(a[1],b[1])
    weights=np.where(types==1,1-prediction,prediction)
    return prediction,in_common,weights,models


def estimates(f,weights,scope,method):
    rows=[]
    sw=pd.Series(weights,index=f.index)
    r=f[f[RESULTS].notna().all(axis=1)].copy()
    for y in RESULTS:
        wp=sw[r.index].where(r.type.eq("planted"),0)
        wn=sw[r.index].where(r.type.eq("natural"),0)
        tp=np.average(r[y],weights=wp);tn=np.average(r[y],weights=wn)
        d=(wp*(r[y]-tp)/wp.sum()-wn*(r[y]-tn)/wn.sum()).groupby(r.block_2).sum()
        n=len(d);se=float(np.sqrt(np.square(d).sum()*n/(n-1))) if n>1 else np.nan
        rows.append({"scope":scope,"method":method,"outcome":y,"pf_mpdd_pct":tp,"nf_mpdd_pct":tn,
            "difference_pp":tp-tn,"n":len(r),"blocks":n,"pf_ESS":wp.sum()**2/np.dot(wp,wp),
            "nf_ESS":wn.sum()**2/np.dot(wn,wn),"lower":tp-tn-1.96*se,"upper":tp-tn+1.96*se})
    return rows


def main():
    RUN.mkdir(parents=True,exist_ok=True)
    g=cohort()
    balance=[];effects=[];notes=[]
    settings={"radius_km":150,"elevation_m":300,"component_sigma":1.0}
    for scope in (.80,.70):
        present=np.where(g.type.eq("planted"),g.planted_eligible&g.planted_share_of_mapped_forest.ge(scope),
                         g.natural_eligible&g.natural_share_of_mapped_forest.ge(scope))
        f=g[present&~g.space_reserved&g[COV].notna().all(axis=1)].copy()
        info={"scope":scope,"dominant_before_covariate_screen":int(present.sum()),
              "eligible_development_grids":len(f),"pf":int(f.type.eq("planted").sum()),"nf":int(f.type.eq("natural").sum())}
        notes.append(info)
        un=np.ones(len(f))
        balance.extend(smd(f,un,scope,"unadjusted"))
        effects.extend(estimates(f,un,scope,"unadjusted"))
        suffix=int(scope*100)
        for k in (1,5):
            m,kept,weights=match(f,k,settings)
            parquet_atomic(m,RUN/f"dominance_{suffix}_K{k}.parquet")
            balance.extend(smd(kept,weights,scope,f"KNN{k}"))
            effects.extend(estimates(kept,weights,scope,f"KNN{k}"))
        for kind in ("logit","tree"):
            prop,support,w,models=crossfit(f,kind)
            p=f[["grid_id","region","development_fold","type"]].copy()
            p["propensity"]=prop;p["support"]=support;p["overlap_weight"]=w
            parquet_atomic(p,RUN/f"dominance_{suffix}_{kind}.parquet")
            joblib.dump(models,RUN/f"dominance_{suffix}_{kind}_estimators.joblib")
            balance.extend(smd(f.loc[support],w[support],scope,kind+"_overlap"))
            effects.extend(estimates(f.loc[support],w[support],scope,kind+"_overlap"))
        print("R2_CROSS_GRID_HYDRO",info,flush=True)
    out=pd.DataFrame(balance)
    out.to_csv(ROOT/"tables/matched_balance.csv",index=False)
    pd.DataFrame(effects).to_csv(RUN/"hydro_estimates.csv",index=False)
    save_json(RUN/"receipt.json",{"status":"PASS","rows":len(effects),"scope":"Hydrological C02 and C04 comparison only; ecological dose-matched comparison remains a distinct experiment.",
      "matching":settings,"training_variables":COV,"outcomes":RESULTS,
      "coverage":notes,"forest_identity":"2000 strictly preceding measured 2001–2005 hydro support",
      "spatial_assignment":"Round2 discovery blocks only, three block-wise propensity fits",
      "estimand":"Baseline-dominant grid conditional difference in mean monthly accepted event MPDD. 2° block linearized SEs; weight models held fixed. No forest-switch causal claim.",
      "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    main()
