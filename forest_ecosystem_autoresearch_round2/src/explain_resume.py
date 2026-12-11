"""Model attribution and same-donor diagnostic scenarios on native T2 support."""
import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
import torch
from xgboost import DMatrix, XGBRegressor

from .common import ROOT, parquet_atomic, provenance, read_json, save_json
from .observation_resume import summarize
from .sequence_data import legal_target_windows
from .sequence_models import Data, Forecast, capped_stratified, find_windows
from .temporal_scenarios import DEST as PREVIOUS, forecast, pack

OUT=ROOT/"runs/G_resume"


def feature_array(h,f,s):
    d=np.concatenate([h[:,-1],h[:,-2],h[:,-4:].mean(axis=1),h[:,-12:].mean(axis=1),h.mean(axis=1),s],axis=1)
    issued=np.broadcast_to(d[:,None,:],(len(h),f.shape[1],d.shape[-1]))
    lead=np.broadcast_to(np.linspace(0,1,f.shape[1],dtype=np.float32)[None,:,None],(len(h),f.shape[1],1))
    return np.concatenate([issued,f,lead],axis=-1)


def pick_lead(h,b,c):
    return feature_array(h,b,c)[:,0]


def drives():
    tab=ROOT/"runs/sequence_baselines"
    results=[]
    for name in ("xgb3","xgb6"):
        r=pd.read_csv(tab/f"T2_{name}_dev_time_2_s42/metrics.csv")
        results.append((r.query('scope=="national" and weight=="equal_grid"').skill_vs_seasonal.mean(),name))
    winner=max(results)[1]
    path=tab/f"T2_{winner}_dev_time_2_s42/parameters.joblib"
    return winner,joblib.load(path)["estimators"],path


def attribution():
    dest=OUT/"native_tree_attribution"
    dest.mkdir(parents=True,exist_ok=True)
    model_name,models,weights=drives()
    data=Data("T2",24,8,"dev_time_2",42)
    tr=capped_stratified(data.train,data.grid,data.cal,36000,np.random.default_rng(42))
    dv=capped_stratified(data.dev,data.grid,data.cal,12000,np.random.default_rng(412))
    a,b,c,y,m=pack(data,tr)
    at,bt,ct,yt,mt=pack(data,dv)
    X=pick_lead(a,b,c);V=pick_lead(at,bt,ct)
    f_beg=a.shape[2]*5+c.shape[1]
    n_current=f_beg
    soil=list(range(n_current,n_current+5))+list(range(n_current+13,n_current+18))
    weather=list(range(n_current+5,n_current+10))+list(range(n_current+18,n_current+23))
    s_beg=a.shape[2]*5
    groups={
        "season_location":[s_beg,s_beg+1,s_beg+10,s_beg+11,n_current+10,n_current+11,n_current+12],
        "current_soil":soil,
        "current_weather":weather,
        "static_forest_terrain":list(range(s_beg+2,s_beg+6))+list(range(s_beg+12,s_beg+16)),
        "past_weather_and_disturbance":[i*a.shape[2]+k for i in range(5) for k in range(26)]+list(range(s_beg+6,s_beg+10))+list(range(s_beg+16,s_beg+20)),
        "past_ecology":[i*a.shape[2]+k for i in range(5) for k in range(26,38)],
        "location_only":[s_beg,s_beg+1,s_beg+10,s_beg+11],
        "all":[],
    }
    def cell_effect(m,s,pairs):
        def wave_feature(col):
            return np.unique(np.quantile(X[:,col],np.linspace(0,1,7)))
        metrics=[]
        for i,j in pairs:
            ei=wave_feature(i);ej=wave_feature(j)
            if len(ei)<3 or len(ej)<3:
                continue
            keep=(V[:,i]>=ei[0])&(V[:,i]<=ei[-1])&(V[:,j]>=ej[0])&(V[:,j]<=ej[-1])&s
            q=V[keep]
            e=np.searchsorted(ei,q[:,i],side="right").clip(1,len(ei)-1)-1
            f=np.searchsorted(ej,q[:,j],side="right").clip(1,len(ej)-1)-1
            def eval_at(offset_i,offset_j):
                x=q.copy();x[:,i]=ei[e+offset_i];x[:,j]=ej[f+offset_j]
                return m.predict(x)
            second=eval_at(1,1)-eval_at(0,1)-eval_at(1,0)+eval_at(0,0)
            block=data.grid.block_2.to_numpy()[dv[keep,1]]
            for (c0,c1),ind in pd.DataFrame({"p":e,"q":f}).groupby(["p","q"]).indices.items():
                metrics.append({"feature_1":i,"feature_2":j,"bin_1":c0,"bin_2":c1,"lower_1":ei[c0],"upper_1":ei[c0+1],
                    "lower_2":ej[c1],"upper_2":ej[c1+1],"support":len(ind),"blocks":len(np.unique(block[ind])),
                    "local_second_difference":second[ind].mean() if len(ind)>=30 else np.nan})
        return metrics
    rows=[];which=[];ale=[];ale_pairs=[];shap=[]
    for k,target in enumerate(("EVI_NF","GPP_NF","EVI_PF","GPP_PF")):
        ok=m[:,0,k].astype(bool);valid=mt[:,0,k].astype(bool)
        xc=X[ok]; xq=V[valid]; obs=yt[valid,0,k]*data.target_sd[k]
        raw=models[k].get_booster()
        vector=raw.predict(DMatrix(xq),pred_contribs=True)
        pred=models[k].predict(xq)
        np.testing.assert_allclose(vector.sum(axis=1),pred,atol=2e-5,rtol=2e-5)
        p=dv[valid,1]
        reg=data.grid.region.to_numpy()[p]
        for region in ["all",*sorted(np.unique(reg))]:
            sel=np.ones(len(reg),bool) if region=="all" else (reg==region)
            for f in range(vector.shape[1]-1):
                which.append({"target":target,"region":region,"feature_index":f,"n":int(sel.sum()),
                              "mean_abs_shap":np.abs(vector[sel,f]).mean()*data.target_sd[k]})
        for col in [n_current,n_current+5,n_current+6,n_current+7]:
            knots=np.unique(np.quantile(xc[:,col],np.linspace(0,1,11)))
            if len(knots)<3:
                continue
            keep=(xq[:,col]>=knots[0])&(xq[:,col]<=knots[-1])
            v=xq[keep]
            ind=np.minimum(np.searchsorted(knots,v[:,col],side="right")-1,len(knots)-2)
            l=v.copy();r=v.copy();l[:,col]=knots[ind];r[:,col]=knots[ind+1]
            delta=(models[k].predict(r)-models[k].predict(l))*data.target_sd[k]
            ct0=np.bincount(ind,minlength=len(knots)-1)
            step=np.divide(np.bincount(ind,delta,minlength=len(ct0)),ct0,out=np.zeros(len(ct0)),where=ct0>0)
            accum=np.cumsum(step)-step*.5
            accum-=np.average(accum,weights=ct0)
            for z in range(len(step)):
                ale.append({"target":target,"feature_index":col,"bin":z,"left":knots[z],"right":knots[z+1],
                            "occupancy":ct0[z],"ale":accum[z] if ct0[z]>0 else np.nan,
                            "difference_in_bin":step[z] if ct0[z]>0 else np.nan})
        for row in cell_effect(models[k],valid,[(n_current,n_current+6),(n_current+6,n_current+5)]):
            row["target"]=target
            row["local_second_difference"]*=data.target_sd[k]
            ale_pairs.append(row)
        fitted_base=None
        for group,drop in [("all",[]),*[(n,v) for n,v in groups.items() if n!="all"]]:
            use=np.setdiff1d(np.arange(X.shape[1]),drop)
            t=XGBRegressor(n_estimators=105,max_depth=int(model_name[-1]),learning_rate=.06,tree_method="hist",n_jobs=3,random_state=42)
            t.fit(X[ok][:,use],y[ok,0,k])
            f=t.predict(V[valid][:,use])*data.target_sd[k]
            p=data.grid.iloc[dv[valid,1]][["grid_id","block_2","block_4"]].copy()
            p["delta"]=0. if fitted_base is None else np.abs(f-obs)-np.abs(fitted_base-obs)
            if fitted_base is None:
                fitted_base=f
            rows.append({"target":target,"removed":group,"training_windows":int(ok.sum()),"mae":np.abs(f-obs).mean(),
                         **summarize(p,"delta")})
            joblib.dump({"model":t,"feature_indices":use},dest/f"{target}_{group}.joblib",compress=3)
        for i,origin in enumerate(dv[valid]):
            shap.append((target,origin[0],origin[1],pred[i]*data.target_sd[k],vector[i]*data.target_sd[k]))
        print("G01_NATIVE_TREE",target,len(xq),flush=True)
    pd.DataFrame(rows).to_csv(dest/"feature_group_refits.csv",index=False)
    pd.DataFrame(which).to_csv(dest/"tree_shap_by_region.csv",index=False)
    pd.DataFrame(ale).to_csv(dest/"ale_1d.csv",index=False)
    pd.DataFrame(ale_pairs).to_csv(dest/"ale_2d.csv",index=False)
    np.savez_compressed(dest/"tree_shap.npz",target=np.asarray([a[0] for a in shap]),
           origin=np.asarray([[a[1],a[2]] for a in shap]),predicted=np.asarray([a[3] for a in shap]),attribution=np.stack([a[4] for a in shap]))
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(shap),"model":model_name,
            "feature_layout":"five 38-channel history summaries, 20 static/mask channels, 26 current/mask channels, lead",
            "parameters":str(weights.relative_to(ROOT)),"models_refitted":len(rows),"bivariate_cell_rows":len(ale_pairs),
            "prepared_from":"T2 native R2 development windows; explain statistical model only.","provenance":provenance([Path(__file__)])})


def scenarios():
    dest=OUT/"tree_and_sequence_scenarios"
    dest.mkdir(parents=True,exist_ok=True)
    model_name,models,_=drives()
    data=Data("T2",24,8,"dev_time_2",42)
    raw=pd.read_parquet(PREVIOUS/"scenario_manifest.parquet")
    library=capped_stratified(data.train,data.grid,data.cal,12000,np.random.default_rng(2026))
    a,b,c,_,_=pack(data,library)
    X=pick_lead(a,b,c)
    mu=X.mean(axis=0);sd=np.maximum(X.std(axis=0),.25)
    lib=(X-mu)/sd
    tree=cKDTree(lib)
    cutoff=float(np.quantile(tree.query(lib,k=2,workers=2)[0][:,1],.95))
    totals=[];changes=[]
    for name,rec in raw.groupby("scenario",sort=True):
        ids=rec[["query_origin","query_grid_index"]].to_numpy(dtype=int)
        a,b,c,actual,mask=pack(data,ids)
        a2=a.copy();b2=b.copy()
        keep=rec.accepted.to_numpy().copy()
        if name in ("CF1","CF2","CF4"):
            donor=rec.loc[keep,["donor_origin","donor_grid_index"]].to_numpy(dtype=int)
            assert (data.cal[donor[:,0]+7,1:3].max(axis=1)<=data.cal[ids[keep,0],0]).all()
            aa,bb,_,_,_=pack(data,donor)
            if name=="CF2":
                a2[keep,:16]=aa[:,:16]
            else:
                a2[keep,:,:26]=aa[:,:,:26]
                b2[keep]=bb
        qu=(pick_lead(a2,b2,c)-mu)/sd
        distances=tree.query(qu,k=1,workers=2)[0]
        ok=keep&(distances<=cutoff) if name!="CF0" else keep
        reason=np.where(~keep,rec.reject_reason,np.where(ok,"accepted_both","tree_support_distance"))
        z=feature_array(a,b,c).reshape(-1,X.shape[1]); zz=feature_array(a2,b2,c).reshape(-1,X.shape[1])
        base=np.stack([mdl.predict(z).reshape(len(ids),8)*data.target_sd[k] for k,mdl in enumerate(models)],axis=2)
        change=np.stack([mdl.predict(zz).reshape(len(ids),8)*data.target_sd[k] for k,mdl in enumerate(models)],axis=2)
        diff=change-base
        if name=="CF0":
            np.testing.assert_array_equal(base,change)
        if name=="CF3":
            diff[:,:,2:]=base[:,:,2:]-base[:,:,:2];diff[:,:,:2]=np.nan
        diff[~ok]=np.nan
        gp=data.grid.iloc[ids[:,1]][["grid_id","block_2","block_4","region"]].copy()
        for k in range(4):
            for lead in (1,4,8):
                gp["delta"]=diff[:,lead-1,k]
                changes.append({"scenario":name,"model":"tree_"+model_name,"target_component":k,"lead":lead,
                                 **summarize(gp,"delta")})
        prior=np.load(PREVIOUS/f"{name}_diagnostic_trajectories.npz")
        np.testing.assert_array_equal(prior["query"],ids)
        d0=prior["delta"].copy()
        d0[~ok]=np.nan
        for k in range(4):
            for lead in (1,4,8):
                gp["delta"]=d0[:,lead-1,k]
                changes.append({"scenario":name,"model":"sequence_GRU_shared_support","target_component":k,"lead":lead,
                                 **summarize(gp,"delta")})
        table=rec.assign(tree_distance=distances,final_accept=ok,final_reason=reason)
        totals.append(table)
        np.savez_compressed(dest/f"{name}_matched_predictor_deltas.npz",query=ids,tree_delta=diff,sequence_delta=d0,accepted=ok)
        print("G03_TWO_MODEL_SUPPORT",name,int(ok.sum()),len(ok),flush=True)
    manifest=pd.concat(totals,ignore_index=True)
    parquet_atomic(manifest,dest/"scenario_manifest.parquet")
    pd.DataFrame(changes).to_csv(dest/"conditional_deltas.csv",index=False)
    manifest.groupby(["scenario","final_reason"],observed=True).size().rename("n").reset_index().to_csv(dest/"scenario_coverage.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(manifest),"tree_support_cutoff":cutoff,
        "scenarios":["CF0","CF1","CF2","CF3","CF4"],"scope":"Diagnostic model changes on identical accepted donor/query keys; non-calibrated target prediction and policy forest conversion are outside the estimand.",
        "uncertainty":"Separate 2° and 4° block bootstrap per model; between-model comparison is diagnostic not sampling error.",
        "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["attribution","scenarios"])
    {"attribution":attribution,"scenarios":scenarios}[p.parse_args().command]()

