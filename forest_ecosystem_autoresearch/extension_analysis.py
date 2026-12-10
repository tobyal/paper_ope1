"""Simple conditional models and conservative recovery bounds on real events."""
import argparse
import datetime as dt

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import ROOT, PROTOCOL, json_atomic, parquet_atomic, sha
from extension_context import RUN, DISC, ARMS, registration
from confirmation_report import evaluate

SEASON=["season_sin","season_cos","historical_soil_m3_m3","latitude","longitude"]
HYDRO=["speed_pp_per_pentad","dry_pentads","first_minimum_percentile","days_since_previous_recovery_capped"]
WEATHER=["dry_temperature_c","dry_vpd_kpa","dry_precipitation_mm_day",
         "pre_temperature_c","pre_vpd_kpa","pre_precipitation_mm_day"]
TERRAIN=["elevation_mean_mean","elevation_mean_pf_minus_nf",
         "slope_mean_pf_minus_nf","forest_area_delta_million_m2"]
PREDICTORS=SEASON+HYDRO+WEATHER+TERRAIN
MODELS={"mean":[],"season_background":SEASON,"hydro_context":SEASON+HYDRO,
        "weather_context":SEASON+HYDRO+WEATHER,"terrain_context":PREDICTORS,
        "quadratic":PREDICTORS}
PAIR_TERMS=[("speed_pp_per_pentad","dry_pentads"),("historical_soil_m3_m3","dry_vpd_kpa"),
            ("elevation_mean_pf_minus_nf","dry_vpd_kpa"),("season_sin","dry_temperature_c")]


def weights(f):
    return 1/f.groupby("grid_id").grid_id.transform("size").to_numpy()


def design(f, cols, means, sds, quadratic):
    if not cols:
        return np.ones((len(f),1))
    x=(f[cols].to_numpy(float)-means)/sds
    features=[np.ones((len(f),1)),x]
    if quadratic:
        features.extend([x*x]+[(x[:,cols.index(a)]*x[:,cols.index(b)])[:,None] for a,b in PAIR_TERMS])
    return np.column_stack(features)


def fit(train, cols, quadratic):
    w=weights(train);n=w.sum()
    a=train[cols].to_numpy(float)
    m=np.average(a,weights=w,axis=0)
    std=np.sqrt(np.average((a-m)**2,weights=w,axis=0))
    std=np.where(std>0,std,1)
    x=design(train,cols,m,std,quadratic)
    # The intercept is unpenalized; the rest share a fixed standardized penalty.
    p=np.asarray([0]+[.03*n]*(x.shape[1]-1))
    coefficients=np.linalg.solve(x.T@(w[:,None]*x)+np.diag(p),x.T@(w*train.effect.to_numpy(float)))
    return m,std,coefficients


def metrics():
    registration()
    ready=RUN/"features_complete.json"
    assert ready.exists()
    derived=pd.read_parquet(RUN/"tables/model_features.parquet")
    f=derived.dropna(subset=PREDICTORS+["effect"]).copy()
    counts=(derived.assign(complete_case=derived.index.isin(f.index)).groupby(["arm","year"])
            .complete_case.agg(["size","sum"]).rename(columns={"size":"target_events","sum":"complete_cases"}))
    counts.to_csv(RUN/"tables/model_cohort_flow.csv")
    train=f[f.arm.eq("discovery")]
    lower=train[PREDICTORS].quantile(.01)
    upper=train[PREDICTORS].quantile(.99)
    heads=[];predictions=[]
    comparisons=[
        ("2013_2014_discovery_check",train[train.year.le(2012)],train[train.year.ge(2013)]),
        *[(arm,train,f[f.arm.eq(arm)]) for arm in ARMS],
        ("temporal_train_without_2014",train[train.year.ne(2014)],f[f.arm.eq("temporal")]),
    ]
    for trial,tr,te in comparisons:
        assert not set(zip(tr.grid_id,tr.year)).intersection(zip(te.grid_id,te.year))
        if trial in ("space_calibrated","joint_calibrated"):
            assert not set(tr.block_2)&set(te.block_2)
        if trial in ("temporal","joint_calibrated","temporal_train_without_2014"):
            assert tr.year.max()<te.year.min()
        pred=te[["hydro_event_id","grid_id","block_2","block_4","year","arm","effect"]].copy()
        pred["trial"]=trial
        pred["inside_discovery_marginal_ranges"]=te[PREDICTORS].ge(lower).all(axis=1)&te[PREDICTORS].le(upper).all(axis=1)
        for name,cols in MODELS.items():
            m,s,b=fit(tr,cols,name=="quadratic")
            pred["pred_"+name]=design(te,cols,m,s,name=="quadratic")@b
        for name in MODELS:
            delta=pred["pred_"+name]-pred.effect
            base=(pred.pred_mean-pred.effect).abs()
            pred["gain"]=base-delta.abs()
            n,g,b,point,lo,hi=evaluate(pred,"gain","block_2")
            w=weights(pred)
            heads.append((trial,name,len(tr),n,g,b,np.average(delta.abs(),weights=w),
                         np.sqrt(np.average(delta**2,weights=w)),point,lo,hi,
                         pred.inside_discovery_marginal_ranges.mean()))
        predictions.append(pred.drop(columns="gain"))
        print("R04_TRANSFER",trial,len(tr),len(te),flush=True)
    result=pd.DataFrame(heads,columns=["trial","model","train_events","test_events","test_grids",
        "test_blocks","mae","rmse","mae_gain_vs_mean","gain_lo95","gain_hi95","fraction_in_marginal_train_ranges"])
    result.to_csv(RUN/"tables/model_transfer.csv",index=False)
    parquet_atomic(pd.concat(predictions,ignore_index=True),RUN/"tables/model_predictions.parquet")
    within_grid(train)
    disturbance(f)
    json_atomic(RUN/"model_complete.json",{"status":"PASS","transfer_test_used_for_tuning":False,
        "previously_opened_arms":list(ARMS),"n_model_comparisons":len(result),
        "training_complete_cases":len(train),"code_sha256":sha(ROOT/"extension_analysis.py")})


def within_grid(train):
    fields=["speed_pp_per_pentad","dry_pentads","first_minimum_percentile","dry_vpd_kpa",
            "dry_temperature_c","dry_precipitation_mm_day","days_since_previous_recovery_capped"]
    f=train[train.groupby("grid_id").grid_id.transform("size").ge(2)].copy()
    u=f[fields+["effect"]]-f.groupby("grid_id")[fields+["effect"]].transform("mean")
    w=weights(f);x=u[fields].to_numpy();y=u.effect.to_numpy()
    sd=np.sqrt(np.average(x*x,weights=w,axis=0))
    x=x/np.where(sd>0,sd,1)
    matrix=[];left=[];amount=[]
    for indices in f.groupby("block_2",sort=True).indices.values():
        a=x[indices];v=w[indices]
        matrix.append(a.T@(v[:,None]*a));left.append(a.T@(v*y[indices]));amount.append(v.sum())
    A=np.asarray(matrix);b=np.asarray(left);n=np.asarray(amount)
    def solve(W):
        p=len(fields)
        Q=(W@A.reshape(len(A),-1)).reshape(len(W),p,p)
        Q=Q+np.eye(p)[None,:,:]*(.03*(W@n))[:,None,None]
        return np.linalg.solve(Q,(W@b)[:,:,None])[:,:,0]
    point=solve(np.ones((1,len(A))))[0]
    rng=np.random.default_rng(PROTOCOL["seed"])
    choices=rng.multinomial(len(A),np.full(len(A),1/len(A)),size=1500)
    low,high=np.quantile(solve(choices),[.025,.975],axis=0)
    pd.DataFrame({"feature":fields,"estimate_per_within_grid_sd":point,"lo95":low,"hi95":high,
                  "within_grid_sd":sd,"events":len(f),"grids":f.grid_id.nunique(),"blocks":len(A)}).to_csv(
        RUN/"tables/within_grid_associations.csv",index=False)


def disturbance(f):
    rows=[]
    for arm,z in f.groupby("arm"):
        loss=z.annual_loss_fraction_mean
        fire=z.jun_sep_burn_sum_burned_fraction_mean
        groups={"all":z,"unknown_prior":z[loss.isna()|fire.isna()],
                "both_sources_covered_without_detected_disturbance":z[loss.eq(0)&fire.eq(0)],
                "both_sources_covered_with_detected_disturbance":z[loss.notna()&fire.notna()&(loss.gt(0)|fire.gt(0))]}
        for group,sample in groups.items():
            rows.append((arm,group,*evaluate(sample,"effect","block_2")))
    pd.DataFrame(rows,columns=["arm","prior_disturbance_status","events","grids","blocks","estimate","lo95","hi95"]
                 ).to_csv(RUN/"tables/prior_disturbance_sensitivity.csv",index=False)


def bound_status(f):
    observed=f.eco_recovery_status.eq("two_consecutive_nonnegative")
    yes=observed&f.eco_recovery_upper_days_from_post_start.le(32)
    # Require an additional full composite of uninterrupted follow-up to rule
    # out a first above-baseline observation near the horizon needing confirmation.
    no=((observed&f.eco_recovery_lower_days_from_post_start.gt(32))
        | (f.eco_recovery_status.isin(["48_day_window","repeat_drought"])&
           f.eco_censor_days_from_post_start.ge(40)))
    assert not (yes&no).any()
    return yes.astype(int),(~no).astype(int)


def recovery():
    registration()
    cols=["hydro_event_id","grid_id","block_2","block_4","forest_type","metric","region","drought_type",
        "dry_anomaly","followup_truncated_by_repeat","eco_recovery_status",
        "eco_recovery_lower_days_from_post_start","eco_recovery_upper_days_from_post_start",
        "eco_censor_days_from_post_start"]
    frames=[]
    for path in sorted((DISC/"ecological_response_events/variant=median").glob("*.parquet")):
        f=pd.read_parquet(path,columns=cols)
        f=f[f.dry_anomaly.lt(0)].copy()
        f["lower"],f["upper"]=bound_status(f)
        keys=["hydro_event_id","grid_id","block_2","block_4","metric","region","drought_type",
              "followup_truncated_by_repeat"]
        w=f.pivot(index=keys,columns="forest_type",values=["lower","upper"]).dropna().reset_index()
        w.columns=["_".join(str(s) for s in col if s) for col in w.columns]
        frames.append(w)
    paired=pd.concat(frames,ignore_index=True)
    assert not paired.duplicated(["hydro_event_id","metric"]).any()
    paired["difference_lower"]=paired.lower_planted-paired.upper_natural
    paired["difference_upper"]=paired.upper_planted-paired.lower_natural
    strata=[]
    for metric,g in paired.groupby("metric"):
        groups=[("all",g),("not_truncated_by_repeat",g[~g.followup_truncated_by_repeat]),
                ("repeat_truncated",g[g.followup_truncated_by_repeat]),
                *[(f"region:{k}",h) for k,h in g.groupby("region")]]
        for scope,d in groups:
            for endpoint in ["lower_natural","upper_natural","lower_planted","upper_planted",
                             "difference_lower","difference_upper"]:
                strata.append((metric,scope,endpoint,*evaluate(d,endpoint,"block_2")))
    dest=RUN/"tables";dest.mkdir(exist_ok=True)
    parquet_atomic(paired,dest/"recovery_bound_events.parquet")
    pd.DataFrame(strata,columns=["metric","stratum","endpoint","events","grids","blocks","estimate",
                                 "lo95","hi95"]).to_csv(dest/"recovery_bounds.csv",index=False)
    json_atomic(RUN/"recovery_complete.json",{"status":"PASS","horizon_days":32,
         "paired_adverse_counts":paired.metric.value_counts().to_dict(),"code_sha256":sha(ROOT/"extension_analysis.py")})
    print("R04_RECOVERY_COMPLETE",paired.metric.value_counts().to_dict(),flush=True)


def trajectories():
    """Compare pre, dry and post anomalies in one fixed three-phase cohort."""
    from summarize import comparisons

    registration()
    rows=[]
    for variant in ["median","joint"]:
        for metric in ["evi","gpp"]:
            pair,_=comparisons(DISC,variant,metric)
            x=pair.dropna(subset=["pre","dry","post"]).copy()
            for group,f in [("all",x),*x.groupby("drought_type")]:
                for phase in ("pre","dry","post"):
                    rows.append((variant,metric,group,phase,*evaluate(f,phase,"block_2")))
    table=pd.DataFrame(rows,columns=["variant","metric","drought_type","phase","events","grids",
                                     "blocks","estimate","lo95","hi95"])
    table.to_csv(RUN/"tables/event_phase_trajectories.csv",index=False)
    fig,axs=plt.subplots(1,2,figsize=(8.8,3.5),layout="constrained")
    for metric,ax in zip(("evi","gpp"),axs):
        for variant in ["median","joint"]:
            f=table[(table.metric==metric)&(table.variant==variant)&(table.drought_type=="all")]
            ax.plot(f.phase,f.estimate,marker="o",label=variant)
            ax.fill_between(f.phase,f.lo95,f.hi95,alpha=.15)
        ax.axhline(0,color="0.4",ls="--")
        ax.set_title(metric.upper())
        ax.set_ylabel("PF − NF anomaly" if metric=="evi" else "PF − NF anomaly (g C m⁻² day⁻¹)")
    axs[-1].legend(frameon=False)
    figures=RUN/"figures";figures.mkdir(exist_ok=True)
    fig.savefig(figures/"event_phase_trajectories.png",dpi=180)
    plt.close(fig)
    json_atomic(RUN/"trajectories_complete.json",{"status":"PASS","n_rows":len(table),
         "code_sha256":sha(ROOT/"extension_analysis.py")})
    print("R04_TRAJECTORIES_COMPLETE",len(table),flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("mode",choices=["metrics","recovery","trajectories"])
    {"metrics":metrics,"recovery":recovery,"trajectories":trajectories}[cli.parse_args().mode]()
