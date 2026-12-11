"""Observed-support checks for the 2014 quality sensitivity and paired native QA."""
from pathlib import Path

import numpy as np
import pandas as pd

from .common import ROOT, provenance, save_json
from .panel import V4

DEST=ROOT/"runs/H01/pair_measurement_sensitivity"
COLUMNS=["grid_id","year","slot","block_2","space_reserved","region","individual_evi_pf_minus_nf",
         "individual_gpp_pf_minus_nf","joint_evi_pf_minus_nf","joint_gpp_pf_minus_nf",
         "target_area_m2_pf","target_area_m2_nf","historical_stability_fraction_nf",
         "historical_stability_fraction_pf","prior_loss_fraction_nf","prior_loss_fraction_pf",
         "prior_jun_sep_fire_monthly_fraction_sum_nf","prior_jun_sep_fire_monthly_fraction_sum_pf"]


def reduce(f,val,weight):
    g=f.loc[f[val].notna(),["grid_id","block_2",val,"effective_area"]].copy()
    n=len(g)
    if not n:
        return {"support":0}
    c=g.grid_id.value_counts()
    w=g.grid_id.map(1/c).to_numpy()
    if weight=="forest_area":
        w=w*g.effective_area.to_numpy()/1e6
    z=g[val].to_numpy()
    mu=np.average(z,weights=w)
    se=pd.Series(w*(z-mu)).groupby(g.block_2.to_numpy()).sum().to_numpy()
    blocks=len(se)
    se=np.sqrt(np.square(se).sum()*blocks/(blocks-1))/w.sum() if blocks>1 else np.nan
    return {"support":n,"grids":len(c),"blocks":blocks,"raw_pf_minus_nf":mu,
            "lower_95":mu-1.96*se,"upper_95":mu+1.96*se}


def run():
    DEST.mkdir(parents=True,exist_ok=True)
    items=[]
    prior_fire=["prior_jun_sep_fire_monthly_fraction_sum_nf","prior_jun_sep_fire_monthly_fraction_sum_pf"]
    prior_loss=["prior_loss_fraction_nf","prior_loss_fraction_pf"]
    for year in range(2003,2015):
        f=pd.read_parquet(V4/f"year={year}/pairs.parquet",columns=COLUMNS)
        f=f[~f.space_reserved].copy()
        items.append(f)
    d=pd.concat(items,ignore_index=True)
    d["effective_area"]=d[["target_area_m2_pf","target_area_m2_nf"]].min(axis=1)
    d["fully_stable"]=d[["historical_stability_fraction_nf","historical_stability_fraction_pf"]].min(axis=1,skipna=False).ge(.8)
    d["observed_low_disturbance"]=(d[prior_fire].max(axis=1,skipna=False).le(.01)&d[prior_loss].max(axis=1,skipna=False).le(.01))
    paired_joint=d.joint_evi_pf_minus_nf.notna()&d.joint_gpp_pf_minus_nf.notna()
    f=d.loc[paired_joint].copy()
    out=[]
    for year,subset in (("all_2003_2014",d),("without_2014",d[d.year.ne(2014)]),("2014_only",d[d.year.eq(2014)])):
        for label,q in (("all_eligible",subset),("both_identity_stability_ge_0.8",subset[subset.fully_stable]),
                        ("both_prior_fire_and_loss_le_0.01",subset[subset.observed_low_disturbance])):
            jj=q.loc[paired_joint.reindex(q.index)]
            for support,g,source in (("individual",q,"individual"),("individual_on_joint_rows",jj,"individual"),
                                     ("joint_native",jj,"joint")):
                for metric in ("evi","gpp"):
                    col=f"{source}_{metric}_pf_minus_nf"
                    for w in ("equal_grid","forest_area"):
                        out.append({"sample":year,"cohort":label,"support_type":support,"weight":w,"metric":metric,
                             "unit":"EVI" if metric=="evi" else "kg C m-2 day-1",**reduce(g,col,w)})
    tab=pd.DataFrame(out)
    tab.to_csv(DEST/"cohort_and_measurement_contrasts.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":len(tab),"grid_slots":len(d),"joint_native_grid_slots":len(f),
        "scope":"Raw target paired support comparison only, discovery spatial blocks. Effect refits and 2014 event-cohort sensitivity are distinct.",
        "intervals":"Weighted spatial block cluster standard errors. Stable identity and disturbance unknowns excluded only within their named sensitivity.",
        "provenance":provenance([Path(__file__)])})
    print("H01_NATIVE_SUPPORT_AUDIT",len(d),len(f),len(tab),flush=True)


if __name__=="__main__":
    run()
