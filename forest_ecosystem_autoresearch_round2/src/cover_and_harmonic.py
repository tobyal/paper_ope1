"""Terrain/land-cover common support and nonlocal harmonic season sensitivity."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .common import OPENED, ROOT, provenance, save_json, split_registry
from .ecology_stats import DEST as PANEL
from .observation_resume import summarize
from .panel import V3
from .sequence_data import PACK
from .sequence_models import compute_seasonal

OUT=ROOT/"runs/D_B_measurement_extension"
COLS=[f"prior_lc_{i}_share_of_valid_area" for i in range(1,6)]


def cover():
    out=OUT/"landcover"
    out.mkdir(parents=True,exist_ok=True)
    reg=split_registry()[["grid_id","block_4"]]
    results=[]
    for year in OPENED:
        src=V3/f"year={year}"/"panel.parquet"
        prior=pd.read_parquet(src,columns=["grid_id","forest_type","prior_classified_valid_fraction",*COLS],
                      filters=[("slot","==",0)])
        p=prior[COLS].fillna(0).to_numpy()
        good=prior.prior_classified_valid_fraction.ge(.5).to_numpy()&(p.sum(axis=1)>0)
        prior["dominant_prior_landcover"]=np.where(good,1+p.argmax(axis=1),0)
        paired=prior.pivot(index="grid_id",columns="forest_type",values="dominant_prior_landcover")
        paired=paired.reindex(columns=["natural","planted"]).dropna()
        paired["forest"]="pair"
        paired["cover_stratum"]=np.where((paired.natural>0)&(paired.planted>0),
             np.where(paired.natural.eq(paired.planted),"same_prior_igbp_"+paired.natural.astype(int).astype(str),"different_prior_igbp"),"unknown")
        paired=paired.reset_index()[["grid_id","forest","cover_stratum"]]
        singles=prior[["grid_id","forest_type","dominant_prior_landcover"]].rename(columns={"forest_type":"forest"})
        singles["cover_stratum"]=np.where(singles.dominant_prior_landcover.gt(0),
              "prior_igbp_"+singles.dominant_prior_landcover.astype(str),"unknown")
        for name in ("individual","pair"):
            p=singles if name=="individual" else paired
            f=pd.read_parquet(PANEL/f"year={year}"/f"{name}.parquet",
                 columns=["grid_id","forest","metric","anomaly","block_2","region","space_reserved"],
                 filters=[("cohort","==","individual")])
            f=f.merge(p[["grid_id","forest","cover_stratum"]],on=["grid_id","forest"],how="left",validate="many_to_one")
            f["cover_stratum"]=f.cover_stratum.fillna("unknown")
            f=f.merge(reg,on="grid_id",validate="many_to_one")
            for k,t in f.groupby(["metric","forest","cover_stratum"],observed=True):
                results.append({"year":year,"metric":k[0],"forest":k[1],"cover":k[2],"row_support":len(t),
                 "withdrawn_grid_count":int(t.loc[t.space_reserved,"grid_id"].nunique()),**summarize(t,"anomaly")})
        print("D04_PRIOR_NATIVE_COVER",year,len(results),flush=True)
    pd.DataFrame(results).to_csv(out/"results.csv",index=False)
    save_json(out/"receipt.json",{"status":"PASS","rows":len(results),"scope":"Frozen prior IGBP class-share fields. Unknown prior cover stays an explicit stratum.",
                                 "provenance":provenance([Path(__file__)])})


def harmonic():
    out=OUT/"nonlocal_harmonic"
    out.mkdir(parents=True,exist_ok=True)
    y=np.load(PACK/"ecology.npy",mmap_mode="r")
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    grid=split_registry()
    rows=[]
    t=np.arange(46)*2*np.pi/46
    z=np.column_stack([np.ones(46),np.sin(t),np.cos(t),np.sin(2*t),np.cos(2*t)])
    for role,r in [("development",grid[~grid.space_reserved]),("held_blocks_no_local_calibration",grid[grid.space_reserved])]:
        tr=np.flatnonzero(~grid.space_reserved)
        sample=r.index.to_numpy()
        baseline=compute_seasonal(y,cal,tr,set(range(2003,2015)))
        for year in (2013,2014,2017,2018,2019,2020):
            date=(cal[:,3]==year)
            actual=y[date][:,sample,:]
            a=baseline[date]
            b=z@np.linalg.lstsq(z,a,rcond=None)[0]
            for k,n in enumerate(("EVI_NF","GPP_NF","EVI_PF","GPP_PF")):
                observed=np.isfinite(actual[:,:,k])
                oi,gk=np.nonzero(observed&np.isfinite(a[:,k,None])&np.isfinite(b[:,k,None]))
                f=r.iloc[gk][["grid_id","block_2","block_4"]].copy()
                p=actual[oi,gk,k]
                f["mean_error"]=np.abs(p-a[oi,k])
                f["harmonic_error"]=np.abs(p-b[oi,k])
                f["paired_mae_diff"]=f.harmonic_error-f.mean_error
                rows.append({"role":role,"year":year,"label":n,"natural_n":int(observed.sum()),
                             **summarize(f,"paired_mae_diff")})
    pd.DataFrame(rows).to_csv(out/"results.csv",index=False)
    save_json(out/"receipt.json",{"status":"PASS","rows":len(rows),
        "rule":"Two harmonics fit on earlier calibration years in development grids only; validation/transfer windows never supply test-grid local target calibration.",
        "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("branch",choices=["cover","harmonic"])
    {"cover":cover,"harmonic":harmonic}[p.parse_args().branch]()
