"""Interim scientific evidence figures from published model and observation tables."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

FIG=ROOT/"figures"
OBS=ROOT/"runs/B05/sif_grid_support_and_comparison/adjacent_year_anomaly_agreement.csv"
PRED=ROOT/"runs/T4"


def sif():
    source=pd.read_csv(OBS)
    data=source.query('region=="All" and cohort in ["joint_evi","joint_gpp"]')
    fig,ax=plt.subplots(figsize=(7.4,3.5),layout="constrained")
    marks={"joint_evi":("EVI","#007071",-.10),"joint_gpp":("GPP","#a83c2d",.10)}
    for cohort,(label,color,shift) in marks.items():
        d=data[data.cohort==cohort]
        height=np.arange(len(d))+shift
        var=d.pearson.to_numpy()
        ax.errorbar(var,height,xerr=[var-d.pearson_lo,d.pearson_hi-var],marker="o",
                    capsize=4,linestyle="none",color=color,label=label)
    d=data[data.cohort.eq("joint_evi")]
    ax.set_yticks(np.arange(len(d)),[f"{r.previous}–{r.latest}  (n={r.n:,})" for r in d.itertuples()])
    ax.axvline(0,color="0.65",lw=1)
    ax.set_xlim(0,.55)
    ax.set_xlabel("Pearson r with mixed-grid SIF change (95% spatial block intervals)")
    ax.set_title("Agreement of adjacent-year ecosystem changes")
    ax.legend(frameon=False)
    fig.savefig(FIG/"sif_common_support.png",dpi=200)
    plt.close(fig)


def hydro():
    sources={"Seasonal climatology":"calendar","Ridge":"ridge","XGBoost (depth 6)":"xgb6","BiGRU-attention":"bigru"}
    records=[]
    for label,key in sources.items():
        source=PRED/f"{key}_dev_time_2_s42"
        d=pd.read_csv(source/"metrics.csv").query('scope=="national"').copy()
        outcomes=pd.read_parquet(source/"predictions.parquet",columns=["block_2","obs_FD","obs_SD","est_FD","est_SD"])
        for j,code in d.drought_type.items():
            error=outcomes["est_"+code].to_numpy(dtype=float)-outcomes["obs_"+code].to_numpy(dtype=float)
            for stat,value in (("mae_pp",np.abs(error)),("rmse_pp",error**2)):
                summary=pd.Series(value-value.mean()).groupby(outcomes.block_2).sum().to_numpy()
                n=len(summary)
                sd=np.sqrt(np.square(summary).sum()*n/(n-1))/len(value)
                if stat=="rmse_pp":
                    sd/=2*np.sqrt(value.mean())
                d.loc[j,stat+"_95_error"]=1.96*sd
        records.append(d.assign(model=label))
    table=pd.concat(records,ignore_index=True)
    fig,axes=plt.subplots(1,2,figsize=(9.2,4.2),layout="constrained",sharex=True)
    for ax,(stat,unit) in zip(axes,[("mae_pp","MAE"),("rmse_pp","RMSE")]):
        for code,color,d in [("FD","#126e82",-.17),("SD","#ae5a25",.17)]:
            q=table[table.drought_type.eq(code)].set_index("model").reindex(sources)
            ax.barh(np.arange(len(sources))+d,q[stat],height=.32,color=color,label=code,xerr=q[stat+"_95_error"],capsize=2.5,error_kw={"elinewidth":1})
        ax.set_xlabel(f"{unit} (percentage points of monthly MPDD)")
        ax.set_yticks(np.arange(len(sources)),list(sources))
        ax.invert_yaxis()
        ax.grid(axis="x",alpha=.18)
    axes[-1].legend(frameon=True,loc="lower right")
    fig.suptitle("T4 errors on 626,136 common grid–months · 95% block intervals")
    fig.savefig(FIG/"t4_development_mae_rmse.png",dpi=200)
    plt.close(fig)


if __name__=="__main__":
    FIG.mkdir(exist_ok=True)
    sif()
    hydro()

