"""T1 model diagnostics, exact replay, and cross-fitted observational adjustment."""
from pathlib import Path
import pickle

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from xgboost import DMatrix

from .common import ROOT, parquet_atomic, provenance, read_json, save_json
from .cross_grid import COV, RESULTS, cohort, crossfit
from .event_models import ALL, OUTPUT, SEASON, TERRAIN, WATER, WEATHER, build_model, folds, grid_weight, opened_cohort, score

DEST=ROOT/"runs/G_analysis/development_diagnostics"


def ale(m,validation,train,features):
    x=train[features].to_numpy()
    edges=np.unique(np.quantile(x,np.arange(11)/10))
    keep=validation[features].between(edges[0],edges[-1])
    frame=validation.loc[keep,ALL].copy()
    z=frame[features].to_numpy()
    bin=np.minimum(len(edges)-2,np.searchsorted(edges,z,side="right")-1).clip(0)
    a=frame.copy();b=frame.copy()
    a[features]=edges[bin];b[features]=edges[bin+1]
    delta=m.predict(b)-m.predict(a)
    n=np.bincount(bin,minlength=len(edges)-1)
    mean=np.divide(np.bincount(bin,delta,minlength=len(n)),n,out=np.full(len(n),np.nan),where=n>0)
    cumulative=np.full(len(n),np.nan)
    previous=0.
    for i in range(len(n)):
        if not np.isfinite(mean[i]):
            break
        cumulative[i]=previous+mean[i]/2
        previous+=mean[i]
    valid=np.isfinite(cumulative)
    cumulative[valid]-=np.average(cumulative[valid],weights=n[valid])
    return [{"feature":features,"bin":i,"left":edges[i],"right":edges[i+1],"n":n[i],
             "local_delta":mean[i],"centered_accumulated_effect":cumulative[i],"out_of_training_margin":int((~keep).sum())}
            for i in range(len(n))]


def ale2(m,validation,train,first,second):
    fields=[first,second]
    edges=[np.unique(train[k].quantile(np.arange(6)/5).to_numpy()) for k in fields]
    keep=np.logical_and(*[validation[k].between(e[0],e[-1]) for k,e in zip(fields,edges)])
    test=validation.loc[keep,ALL].copy()
    ix=[np.minimum(len(e)-2,np.searchsorted(e,test[k],side="right")-1).clip(0) for k,e in zip(fields,edges)]
    predictions=[]
    for i,j in ((0,0),(0,1),(1,0),(1,1)):
        x=test.copy()
        x[first]=edges[0][ix[0]+i]
        x[second]=edges[1][ix[1]+j]
        predictions.append(m.predict(x))
    local=predictions[-1]-predictions[1]-predictions[2]+predictions[0]
    result=[]
    for (i,j),loc in pd.DataFrame({"i":ix[0],"j":ix[1]}).groupby(["i","j"]).indices.items():
        result.append({"feature_1":first,"feature_2":second,"bin_1":int(i),"bin_2":int(j),
            "lower_1":edges[0][i],"upper_1":edges[0][i+1],"lower_2":edges[1][j],"upper_2":edges[1][j+1],
            "n":len(loc),"local_second_difference":local[loc].mean() if len(loc)>=20 else np.nan,
            "out_of_training_margin":int((~keep).sum())})
    return result


def observations():
    SOURCE=ROOT/"runs/cross_grid_hydro"
    if not (SOURCE/"receipt.json").exists():
        return
    g=cohort()
    entries=[]
    for dominance in (.8,.7):
        suffix=int(dominance*100)
        p=pd.read_parquet(SOURCE/f"dominance_{suffix}_tree.parquet")
        f=g.merge(p[["grid_id","propensity","support"]],on="grid_id",validate="one_to_one")
        f=f[f[RESULTS].notna().all(axis=1)].copy()
        treated=f.type.eq("planted").astype(float).to_numpy()
        support=f.support.to_numpy()
        q=f.propensity.to_numpy()
        for metric in RESULTS:
            y=f[metric].to_numpy()
            oof=np.full(len(f),np.nan)
            for i in range(3):
                test=f.development_fold.eq(i).to_numpy()
                train=~test
                assert not set(f.loc[train,"block_2"])&set(f.loc[test,"block_2"])
                model=HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=16,l2_regularization=3,random_state=42)
                model.fit(f.loc[train,COV],y[train])
                oof[test]=model.predict(f.loc[test,COV])
            dx=(treated-q)[support];dy=(y-oof)[support]
            value=float(np.dot(dx,dy)/np.dot(dx,dx))
            b=pd.Series(dx*(dy-value*dx)).groupby(f.loc[support,"block_2"].to_numpy()).sum().to_numpy()
            b_n=len(b)
            se=float(np.sqrt(np.square(b).sum()*b_n/(b_n-1))/np.square(dx).sum())
            entries.append({"dominance":dominance,"outcome":metric,"effect_pp":value,"lower":value-1.96*se,
                            "upper":value+1.96*se,"n":len(dx),"blocks":b_n,"overlap_variance":float(np.mean(dx*dx)),
                            "mean_orthogonal_score":float(np.mean(dx*(dy-value*dx)))})
            data=f[["grid_id","block_2","development_fold","propensity","support"]].assign(
                   treatment=treated,outcome=y,outcome_oof=oof)
            parquet_atomic(data,DEST/f"cross_grid_orthogonal_{suffix}_{metric}.parquet")
    pd.DataFrame(entries).to_csv(DEST/"cross_grid_orthogonal_estimates.csv",index=False)
    save_json(DEST/"orthogonal_receipt.json",{"status":"PASS","rows":len(entries),
         "scope":"Cross-grid MPDD conditional association; ecological within-grid residualization remains pending.",
         "method":"Three held-block nuisance fits and orthogonal partial-linear score on propensity common support.",
         "provenance":provenance([Path(__file__)])})


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    current=opened_cohort()
    train=current[current.arm.eq("discovery")]
    setting=read_json(OUTPUT/"parameters.json")["XGB"]["setting"]
    with (OUTPUT/"XGB.pkl").open("rb") as f:
        fitted=pickle.load(f)
    validation=current[current.arm.isin(["temporal","space_calibrated","joint_calibrated"])].copy()
    X=validation[ALL]
    pred=fitted.predict(X)
    replay=np.concatenate([fitted.predict(X.iloc[i:i+128]) for i in range(0,len(X),128)])
    np.testing.assert_allclose(pred,replay,rtol=0,atol=1e-7)
    contributions=fitted.get_booster().predict(DMatrix(X),pred_contribs=True)
    np.testing.assert_allclose(contributions.sum(axis=1),pred,rtol=0,atol=1e-5)
    cols=validation[["hydro_event_id","grid_id","block_2","arm","effect"]].copy()
    cols["base_prediction"]=pred;cols["replay_prediction"]=replay
    for i,x in enumerate(ALL):
        cols["TreeSHAP_"+x]=contributions[:,i]
    cols["TreeSHAP_expected_value"]=contributions[:,-1]
    parquet_atomic(cols,DEST/"G01_SHAP_CF0_replay.parquet")
    effects=[r for key in ("dry_vpd_kpa","speed_pp_per_pentad","dry_pentads","dry_temperature_c")
             for r in ale(fitted,validation,train,key)]
    pd.DataFrame(effects).to_csv(DEST/"univariate_ale.csv",index=False)
    surfaces=ale2(fitted,validation,train,"speed_pp_per_pentad","dry_pentads")+ale2(
                  fitted,validation,train,"dry_vpd_kpa","historical_soil_m3_m3")
    pd.DataFrame(surfaces).to_csv(DEST/"bivariate_local_ale_cells.csv",index=False)
    groups={"all":[], "season_location":SEASON[:2]+SEASON[-2:], "current_hydrology":WATER[:3],
            "weather":WEATHER,"terrain_forest":TERRAIN,"past_hydro":WATER[3:]+SEASON[2:3],
            "coordinates_only":SEASON[-2:]}
    trials=[]
    for label,tr,te in folds(train):
        for group,omit in groups.items():
            incl=[name for name in ALL if name not in omit]
            m=build_model("XGB",setting).fit(tr[incl],tr.effect,sample_weight=grid_weight(tr))
            estimate=m.predict(te[incl]);w=grid_weight(te)
            item=score(te.effect.to_numpy(),estimate,w)
            trials.append({"fold":label,"dropped":group,"targets":len(te),"grids":te.grid_id.nunique(),**item})
    pd.DataFrame(trials).to_csv(DEST/"G01_G04_ablation.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":len(cols),"training_events":len(train),
        "model_scope":"R04 GPP event bridge XGBoost; no continuous-model or ecological-history attribution claimed.",
        "CF0_max_absolute_difference":float(np.max(np.abs(pred-replay))),
        "TreeSHAP_background":"XGBoost tree-path-dependent expected value from the fitted training trees.",
        "ALE_note":"Two bivariate locally supported second differences; unsupported cells carry no scientific estimate.",
        "ablation_trials":len(trials),"provenance":provenance([Path(__file__)])})
    print("G01_ACTUAL_TREE_SHAP_ALE_CF0",len(cols),len(trials),flush=True)
    observations()


if __name__=="__main__":
    main()
