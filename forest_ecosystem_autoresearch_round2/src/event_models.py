"""Actual R04-cohort bridge models; the expanded event matrix has separate status."""
import argparse
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import SplineTransformer,StandardScaler
from xgboost import XGBRegressor

from .common import CFG,PRIOR,ROOT,parquet_atomic,provenance,save_json,split_registry,verify_frozen

R04=PRIOR/"runs/extension_r04/tables"
PROOF=ROOT/"runs/F01/T1_R04_mean_ridge_quadratic"
OUTPUT=ROOT/"runs/F02/T1_GPP_R04_Bridge"
SEASON=["season_sin","season_cos","historical_soil_m3_m3","latitude","longitude"]
WATER=["speed_pp_per_pentad","dry_pentads","first_minimum_percentile","days_since_previous_recovery_capped"]
WEATHER=["dry_temperature_c","dry_vpd_kpa","dry_precipitation_mm_day",
         "pre_temperature_c","pre_vpd_kpa","pre_precipitation_mm_day"]
TERRAIN=["elevation_mean_mean","elevation_mean_pf_minus_nf","slope_mean_pf_minus_nf","forest_area_delta_million_m2"]
ALL=SEASON+WATER+WEATHER+TERRAIN
TERMS=[("speed_pp_per_pentad","dry_pentads"),("historical_soil_m3_m3","dry_vpd_kpa"),
       ("elevation_mean_pf_minus_nf","dry_vpd_kpa"),("season_sin","dry_temperature_c")]
ARMS=["temporal","space_calibrated","joint_calibrated"]


def grid_weight(frame):
    return 1/frame.groupby("grid_id").grid_id.transform("size").to_numpy()


def score(y,p,w):
    mean=np.average(y,weights=w);pm=np.average(p,weights=w)
    d=p-y
    a=np.average((y-mean)**2,weights=w)
    b=np.average((p-pm)**2,weights=w)
    mse=np.average(d*d,weights=w)
    return {"MAE":np.average(np.abs(d),weights=w),"RMSE":np.sqrt(mse),
            "R2":1-mse/a if a else np.nan,
            "correlation":np.average((p-pm)*(y-mean),weights=w)/np.sqrt(a*b) if a*b else np.nan,
            "bias":np.average(d,weights=w)}


def design(f,cols,mu,sigma,quadratic=False):
    x=(f[cols].to_numpy(float)-mu)/sigma
    parts=[np.ones((len(f),1)),x]
    if quadratic:
        parts.extend([x*x,*[(x[:,cols.index(a)]*x[:,cols.index(b)])[:,None] for a,b in TERMS]])
    return np.column_stack(parts)


def ridge_fit(tr,cols,quad):
    w=grid_weight(tr)
    x=tr[cols].to_numpy(float)
    mu=np.average(x,axis=0,weights=w);sigma=np.sqrt(np.average((x-mu)**2,axis=0,weights=w))
    sigma=np.where(sigma>0,sigma,1)
    mat=design(tr,cols,mu,sigma,quad)
    d=np.diag([0]+[.03*w.sum()]*(mat.shape[1]-1))
    beta=np.linalg.solve(mat.T@(w[:,None]*mat)+d,mat.T@(w*tr.effect.to_numpy()))
    return mu,sigma,beta


def opened_cohort():
    f=pd.read_parquet(R04/"model_features.parquet").dropna(subset=ALL+["effect"]).copy()
    assert not f.duplicated(["hydro_event_id","arm"]).any()
    folds=split_registry()[["grid_id","development_fold"]]
    f=f.merge(folds,on="grid_id",validate="many_to_one")
    assert not f.year.isin([2015,2016]).any()
    return f


def baseline():
    verify_frozen()
    f=opened_cohort();train=f[f.arm.eq("discovery")]
    original=pd.read_csv(R04/"model_transfer.csv")
    PROOF.mkdir(parents=True,exist_ok=True)
    stats=[];predictions=[];parameters={}
    for label,cols,quad in [("mean",[],False),("terrain_context",ALL,False),("quadratic",ALL,True)]:
        mu,sigma,beta=ridge_fit(train,cols,quad)
        parameters[label]={"fields":cols,"mean":mu.tolist(),"scale":sigma.tolist(),"fitted":beta.tolist()}
        for arm in ARMS:
            te=f[f.arm.eq(arm)]
            prediction=design(te,cols,mu,sigma,quad)@beta
            s=score(te.effect.to_numpy(),prediction,grid_weight(te))
            old=original[original.trial.eq(arm)&original.model.eq(label)].iloc[0]
            assert len(te)==old.test_events and np.allclose([s["MAE"],s["RMSE"]],[old.mae,old.rmse],atol=1e-10,rtol=0)
            stats.append({"model":label,"arm":arm,"targets":len(te),"training":len(train),**s})
            predictions.append(te[["hydro_event_id","grid_id","block_2","year","arm","effect"]]
                .assign(prediction=prediction,model=label))
    pd.DataFrame(stats).to_csv(PROOF/"recomputed_metrics.csv",index=False)
    parquet_atomic(pd.concat(predictions),PROOF/"predictions.parquet")
    save_json(PROOF/"parameters.json",parameters)
    save_json(PROOF/"receipt.json",{"status":"PASS","rows":sum(s["targets"] for s in stats),
        "training_events":len(train),"models_refit":3,"old_R04_score_agreement_atol":1e-10,
        "eco_years":"2003–2014 + 2017–2020 already-opened transfer","provenance":provenance([Path(__file__)])})
    print("T1_R04_BASELINES_REAL_REFIT",len(train),len(stats),flush=True)


def build_model(label,setting):
    if label=="GAM":
        return make_pipeline(SplineTransformer(n_knots=(4,7)[setting],degree=3,include_bias=False),
                             StandardScaler(),Ridge(alpha=(10.,30.)[setting]))
    if label=="RF":
        return RandomForestRegressor(n_estimators=100,max_depth=(5,10)[setting],
                                    min_samples_leaf=(35,18)[setting],n_jobs=2,random_state=42)
    return XGBRegressor(n_estimators=(180,250)[setting],max_depth=(2,4)[setting],learning_rate=.04,
                       min_child_weight=(20.,12.)[setting],subsample=.9,colsample_bytree=.9,
                       tree_method="hist",n_jobs=2,random_state=42)


def fit(model,tr):
    weight=grid_weight(tr)
    if hasattr(model,"steps"):
        model.fit(tr[ALL],tr.effect,ridge__sample_weight=weight)
    else:
        model.fit(tr[ALL],tr.effect,sample_weight=weight)
    return model


def folds(train):
    for record in CFG["splits"]["temporal_development"]:
        a,b=record["train"];c,d=record["validation"]
        tr=train[train.year.between(a,b)];te=train[train.year.between(c,d)]
        assert tr.year.max()<te.year.min()
        yield record["id"],tr,te
    for i in range(3):
        tr=train[train.development_fold.ne(i)];te=train[train.development_fold.eq(i)]
        assert not set(tr.block_2)&set(te.block_2)
        yield f"dev_space_{i}",tr,te


def nonlinearity():
    verify_frozen()
    f=opened_cohort();train=f[f.arm.eq("discovery")]
    OUTPUT.mkdir(parents=True,exist_ok=True)
    stats=[];preds=[];configs={}
    for label in ("GAM","RF","XGB"):
        choices=[]
        for setting in range(2):
            values=[]
            for split,tr,te in folds(train):
                m=fit(build_model(label,setting),tr)
                prediction=m.predict(te[ALL])
                s=score(te.effect.to_numpy(),prediction,grid_weight(te))
                values.append(s["MAE"])
                stats.append({"model":label,"stage":"development","setting":setting,"split":split,
                    "train_events":len(tr),"test_events":len(te),**s})
                print("T1_MODEL_DEVELOPMENT",label,setting,split,round(s["MAE"],6),flush=True)
            choices.append(np.mean(values))
        best=int(np.argmin(choices))
        m=fit(build_model(label,best),train)
        configs[label]={"setting":best,"development_mean_mae":[float(x) for x in choices],"fields":ALL,
                        "train_events":len(train),"model_role":"retrospective event conditional reconstruction"}
        with (OUTPUT/(label+".pkl")).open("wb") as out:
            pickle.dump(m,out)
        for split in ARMS:
            te=f[f.arm.eq(split)]
            p=m.predict(te[ALL]);s=score(te.effect.to_numpy(),p,grid_weight(te))
            stats.append({"model":label,"stage":"previously_opened_transfer","setting":best,"split":split,
                "train_events":len(train),"test_events":len(te),**s})
            preds.append(te[["hydro_event_id","grid_id","block_2","year","arm","effect"]].assign(prediction=p,model=label))
    pd.DataFrame(stats).to_csv(OUTPUT/"metrics.csv",index=False)
    parquet_atomic(pd.concat(preds,ignore_index=True),OUTPUT/"predictions.parquet")
    save_json(OUTPUT/"parameters.json",configs)
    save_json(OUTPUT/"receipt.json",{"status":"PASS_GPP_R04_BRIDGE_ONLY","models":3,
        "comparisons":len(stats),"expanded_EVI_GPP_T1_matrix_complete":False,
        "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("phase",choices=["bridge","nonlinear_bridge"])
    {"bridge":baseline,"nonlinear_bridge":nonlinearity}[parser.parse_args().phase]()
