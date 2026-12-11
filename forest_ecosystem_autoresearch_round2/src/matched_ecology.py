"""Ecological comparison on matched grids and comparable realized exposure."""
from pathlib import Path

import numpy as np
import pandas as pd

from .common import ROOT, parquet_atomic, provenance, save_json
from .ecology_stats import DEST as PANEL

CROSS=ROOT/"runs/cross_grid_hydro"
DEST=ROOT/"runs/C02/ecology_matched_exposure"
COLUMNS=["grid_id","slot","metric","forest","block_2","region","anomaly","standardized","root_pct","weather_vpd","weather_temp","phase"]


def paired_estimate(f,target):
    valid=f[target].notna()
    f=f.loc[valid]
    if f.empty:
        return {"n":0}
    # Re-normalize donors only after joint covariate and target support, then
    # give each distinct focal PF grid equal weight across its times.
    denominator=f.groupby(["pf_id","year","slot","metric"])[target].transform("size")
    unique=f[["pf_id","year","slot","metric"]].drop_duplicates()
    per=f.pf_id.map(unique.pf_id.value_counts())
    w=1/(denominator*per)
    v=f[target].to_numpy()
    mean=np.average(v,weights=w)
    # Report the larger clustering standard error on either side as a
    # sensitivity to repeat usage of the same matched donor grids.
    ses=[]
    for block in ("block_2_pf","block_2_nf"):
        r=pd.Series((w*(v-mean)).to_numpy()).groupby(f[block].to_numpy()).sum()
        b=len(r)
        if b>1:
            ses.append(np.sqrt(np.square(r).sum()*b/(b-1))/w.sum())
    se=max(ses) if ses else np.nan
    return {"n":len(v),"pf_grids":f.pf_id.nunique(),"nf_grids":f.nf_id.nunique(),
            "focal_origins":len(unique),"effect":mean,"lower":mean-1.96*se,"upper":mean+1.96*se}


def run():
    DEST.mkdir(parents=True,exist_ok=True)
    years=(2003,2004,2005)
    rules={"root_pct_difference_pp":10,"vpd_difference_kpa":.5,"temperature_difference_c":2}
    periods={}
    for y in years:
        f=pd.read_parquet(PANEL/f"year={y}"/"individual.parquet",columns=COLUMNS)
        p=f[f.forest.eq("planted")].drop(columns="forest").rename(columns={"grid_id":"pf_id"})
        n=f[f.forest.eq("natural")].drop(columns="forest").rename(columns={"grid_id":"nf_id"})
        periods[y]=(p,n)
    notes=[];stats=[]
    for d in (80,70):
        for k in (1,5):
            pairs=pd.read_parquet(CROSS/f"dominance_{d}_K{k}.parquet")
            collected=[]
            for yr,(p,n) in periods.items():
                selection=p.merge(pairs,on="pf_id",validate="many_to_many")
                selection=selection.merge(n,on=["nf_id","slot","metric"],suffixes=("_pf","_nf"),validate="many_to_one")
                same=selection.phase_pf.eq(selection.phase_nf)&selection.phase_pf.ne(4)
                considered=selection[["anomaly_pf","anomaly_nf"]].notna().all(axis=1)
                selected=(same&
                    (selection.root_pct_pf-selection.root_pct_nf).abs().le(rules["root_pct_difference_pp"])&
                    (selection.weather_vpd_pf-selection.weather_vpd_nf).abs().le(rules["vpd_difference_kpa"])&
                    (selection.weather_temp_pf-selection.weather_temp_nf).abs().le(rules["temperature_difference_c"]))
                selection["year"]=yr
                comparison=selection[selected&considered].copy()
                comparison["absolute_effect"]=comparison.anomaly_pf-comparison.anomaly_nf
                comparison["standardized_effect"]=comparison.standardized_pf-comparison.standardized_nf
                collected.append(comparison)
                notes.append({"dominance":d,"neighbors":k,"year":yr,"pair_candidates":len(selection),
                    "phase_compatible":int(same.sum()),"with_observed_targets":int(considered.sum()),
                    "eligible_dose_and_target":len(comparison)})
            combined=pd.concat(collected,ignore_index=True)
            parquet_atomic(combined,DEST/f"ecology_{d}_K{k}.parquet")
            for metric,by in combined.groupby("metric"):
                for region,zone in [("All",by),*list(by.groupby("region_pf"))]:
                    for name in ("absolute_effect","standardized_effect"):
                        stats.append({"dominance":d,"neighbors":k,"metric":metric,"region":region,"endpoint":name,
                                     "unit":"standardized" if name.startswith("standardized") else
                                     ("EVI" if metric=="evi" else "kg C m-2 day-1"),
                                     **paired_estimate(zone,name)})
            print("C02_MATCHED_ECOLOGY",d,k,len(combined),flush=True)
    pd.DataFrame(notes).to_csv(DEST/"coverage.csv",index=False)
    pd.DataFrame(stats).to_csv(DEST/"paired_ecological_estimates.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":sum(x["eligible_dose_and_target"] for x in notes),
           "years":list(years),"conditioning":rules,"comparison":"Matched pre-period climate/topography, same composite and phase, separate similar water and atmospheric exposure requirements.",
           "scientific_scope":"Observed condition comparison on overlapping dominant grids. Reuse of donors documented; no causal forest conversion estimate.",
           "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    run()
