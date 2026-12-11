"""Produce figures using only observed/result tables and their declared uncertainty."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

F=ROOT/"figures"
T=ROOT/"tables"
C={"evi":"#106f79","gpp":"#ac502d"}
U={"evi":"EVI anomaly","gpp":"GPP anomaly (kg C m$^{-2}$ day$^{-1}$)"}


def save(fig,name):
    fig.savefig(F/name,dpi=200)
    plt.close(fig)


def trajectory():
    x=pd.read_csv(T/"event_trajectory_time_bins.csv")
    anchor=x[(x.year==2014)&(x.anchor=="first_low")&(x.endpoint=="pair_anomaly")&(x.event_type=="FD")]
    fig,axes=plt.subplots(1,2,figsize=(10,3.7),layout="constrained")
    for (metric,ax) in zip(("evi","gpp"),axes):
        for subtype,grp in anchor[anchor.metric.eq(metric)].groupby("cohort",observed=True):
            y=grp.sort_values("bin")
            leg=("Fixed central cohort" if subtype.startswith("fixed") else "Available at each bin")
            lc="--" if subtype.startswith("fixed") else "-"
            bg=y.bin.to_numpy()*8+4
            ax.plot(bg,y["mean"],lc,label=f"{leg} (n {y.n.min():,}–{y.n.max():,})",color=C[metric])
            ax.fill_between(bg,y.lower,y.upper,color=C[metric],alpha=.14)
        ax.axvline(0,color=".7");ax.axhline(0,color=".7",lw=.75)
        ax.set_xlabel("Days from first low-water composite")
        ax.set_ylabel("PF−NF · "+U[metric])
        ax.legend(fontsize=7,frameon=False)
    fig.suptitle("2014 flash drought trajectories · 95% spatial intervals")
    save(fig,"round2_ecological_trajectories.png")


def curve():
    fig,axes=plt.subplots(1,2,figsize=(10,3.7),layout="constrained")
    for (metric,ax) in zip(("evi","gpp"),axes):
        src=ROOT/"runs/D_resume/panel"/metric/"pair/exposure_bins.csv"
        d=pd.read_csv(src)
        d=d[(d.split=="dev_time_2")&(d.feature=="water")].reset_index(drop=True)
        m=d.effect.notna()&d.lo_2.notna()&d.hi_2.notna()
        d=d.loc[m];ix=np.arange(len(d))
        e1=np.maximum(0,d.effect-d.lo_2);e2=np.maximum(0,d.hi_2-d.effect)
        ax.errorbar(ix,d.effect,yerr=[e1,e2],fmt="o-",capsize=3,color=C[metric])
        ax.set_xticks(ix,[f"{k}\nn={n:,}" for k,n in zip(d.bin,d.n)],rotation=10,fontsize=7)
        ax.set_xlabel("Training-defined soil moisture percentile bins")
        ax.set_ylabel("PF−NF · "+U[metric])
        ax.axhline(0,color=".6",lw=.75)
    fig.suptitle("Observed continuous response · held fold · 95% block bootstrap")
    save(fig,"round2_exposure_response.png")


def lag():
    tab=pd.read_csv(T/"lag_effects.csv")
    d=tab[(tab.target=="PF−NF")&(tab.method=="nonlinear cross-basis")&(tab.penalty==30)&
          (tab.exposure=="root_pct")&(tab.training_quantile==.1)]
    fig,axes=plt.subplots(1,2,figsize=(9.2,3.7),layout="constrained")
    lags=["0","1–2","3–4","5–8","9–16"]
    for (metric,ax) in zip(("evi","gpp"),axes):
        x=d[d.metric.eq(metric)].groupby("lag_bin").effect.agg(["median","min","max","size"]).reindex(lags)
        i=np.arange(len(x))
        ax.plot(i,x["median"],"o-",color=C[metric])
        ax.fill_between(i,x["min"],x["max"],alpha=.18,color=C[metric])
        ax.set_xticks(i,lags)
        ax.set_xlabel("Lag in native composites")
        ax.set_ylabel("PF−NF · "+U[metric])
        ax.axhline(0,color=".6",lw=.75)
    fig.suptitle("Low-water lag-response direction · band shows five development folds")
    save(fig,"round2_lag_development.png")


def region():
    path=ROOT/"runs/C02/ecology_matched_exposure/paired_ecological_estimates.csv"
    s=pd.read_csv(path)
    print(s.columns.tolist(),flush=True)
    s=s[(s.dominance==80)&(s.neighbors==5)&(s.endpoint=="absolute_effect")]
    fig,axes=plt.subplots(1,2,figsize=(10,4.6),layout="constrained")
    for metric,ax in zip(("evi","gpp"),axes):
        d=s[s.metric.eq(metric)].dropna(subset=["effect","lower","upper"]).sort_values("region")
        i=np.arange(len(d))
        ax.errorbar(d.effect,i,xerr=[np.maximum(0,d.effect-d.lower),np.maximum(0,d.upper-d.effect)],
                   fmt="o",capsize=3,color=C[metric])
        ax.set_yticks(i,[f"{x} ({y:,})" for x,y in zip(d.region,d.focal_origins)],fontsize=7)
        ax.set_xlabel("PF−NF · "+U[metric])
        ax.axvline(0,color=".6",lw=.75)
    fig.suptitle("Dominant grid matching · regional support and 95% intervals")
    save(fig,"round2_matched_regions.png")


def predict():
    d=pd.read_csv(T/"model_metrics.csv",low_memory=False)
    d=d[(d.task.isin(["T2","T3"]))&(d.region=="all")&(d.weighting=="equal_grid")&
        (d.role=="joint_local_calibration")&(d.target=="GPP_PF_minus_NF")&(d.lead==1)]
    fig,ax=plt.subplots(figsize=(8.6,4.5),layout="constrained")
    measured=d[d.model.isin(["seasonal","xgb3","xgb6","gru","tcn","patch"])].copy()
    if measured.empty:
        plt.close(fig)
        return
    measured=measured.drop_duplicates(["task","model"]).sort_values(["task","mae"])
    i=np.arange(len(measured))
    low=measured.delta_l95_2
    high=measured.delta_u95_2
    # Both limits are plotted as direct intervals for the paired absolute error
    # difference, rather than being mistaken for model prediction intervals.
    mid=(low+high)*.5
    useful=low.notna()&high.notna()
    ax.errorbar(mid[useful],i[useful],xerr=[mid[useful]-low[useful],high[useful]-mid[useful]],fmt="o",capsize=3,color="#245866")
    labels=[f"{a} {b} (n={int(c):,})" for a,b,c in zip(measured.task,measured.model,measured.target_rows)]
    ax.set_yticks(i,labels)
    ax.axvline(0,color=".6",lw=.75)
    ax.set_xlabel("Paired absolute-error difference against zero anomaly (kg C m$^{-2}$ day$^{-1}$)")
    ax.set_title("Joint transfer, GPP PF−NF · 95% spatial intervals")
    save(fig,"round2_joint_transfer_error.png")


if __name__=="__main__":
    F.mkdir(exist_ok=True)
    trajectory();curve();lag();region();predict()
