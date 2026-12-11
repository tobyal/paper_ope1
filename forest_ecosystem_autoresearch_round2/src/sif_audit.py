"""Frozen, mixed-grid coarse SIF comparison on identical composite periods."""
from pathlib import Path

import numpy as np
import pandas as pd

from .common import BASE, ROOT, day, parquet_atomic, provenance, save_json, split_registry, verify_frozen
from .panel import V3

DEST=ROOT/"runs/B05/sif_grid_support_and_comparison"
SIF_COLUMNS=[
    "grid_id","period_start","period_end","source_nominal_period_days","analysis_period_days",
    "year_end_source_bound_not_explicit","eligible_within_2020_without_future_support_assumption",
    "total_grid_area","mapped_forest_fraction","forest_map_year","forest_specific_observation",
    "sif_dc_area_weighted_mean","sif_dc_valid_area_fraction","sif_dc_contributing_native_cells",
    "source_sha256","sif_units",
]
PANEL_COLUMNS=[
    "grid_id","forest_type","target_area_m2","forest_map_year","period_start","slot",
    "evi_period_end_exclusive","gpp_period_end_exclusive","individual_evi","individual_gpp",
    "joint_evi","joint_gpp","evi_valid_area_fraction","gpp_valid_area_fraction",
    "joint_evi_valid_area_fraction","joint_gpp_valid_area_fraction",
]


def paired_stats(data, metric, seed=42):
    if data.empty:
        return {}
    x,y=data[["sif_change",metric+"_change"]].to_numpy().T
    pairs=np.column_stack([x,y,x*x,y*y,x*y,np.sign(x)==np.sign(y),np.ones(len(x))])
    aggregate=pd.DataFrame(pairs).groupby(data.block_2.to_numpy()).sum().to_numpy()
    totals=aggregate.sum(axis=0)
    def calculate(a):
        sx,sy,sxx,syy,sxy,d,n=np.moveaxis(a,-1,0)
        vv=(sxx-sx*sx/n)*(syy-sy*sy/n)
        return [(sxy-sx*sy/n)/np.sqrt(np.maximum(vv,1e-30)),d/n]
    r,p=calculate(totals)
    rng=np.random.default_rng(seed)
    samples=aggregate[rng.integers(len(aggregate),size=(599,len(aggregate)))].sum(axis=1)
    intervals=np.quantile(calculate(samples),[.025,.975],axis=1).T
    return {"n":len(x),"grids":data.grid_id.nunique(),"blocks":len(aggregate),
            "pearson":r,"sign_agreement":p,"pearson_lo":intervals[0,0],"pearson_hi":intervals[0,1],
            "sign_lo":intervals[1,0],"sign_hi":intervals[1,1]}


def mixed_forest(p, eligible_fraction=.8):
    area=p.target_area_m2.to_numpy()
    results=p[["grid_id"]].copy()
    results["eligible_area"]=area
    results["non_matching_map_area"]=np.where(p.same_map,0,area)
    for label,metrics in (("individual",("evi","gpp")),("joint",("evi","gpp"))):
        for metric in metrics:
            v=p[label+"_"+metric].to_numpy()
            fraction=p[(label+"_" if label=="joint" else "")+metric+"_valid_area_fraction"].to_numpy()
            valid=np.isfinite(v)&np.isfinite(fraction)&p[metric+"_same_end"].to_numpy()&p.same_map.to_numpy()
            w=np.where(valid,area*np.clip(fraction,0,1),0)
            results[label+"_"+metric+"_mass"]=np.where(valid,v*w,0)
            results[label+"_"+metric+"_observed_area"]=w
    return results.groupby("grid_id",sort=False).sum()


def comparison(p,sif,grid,slot):
    pair=sif.join(grid.set_index("grid_id")[["block_2","region"]],on="grid_id",validate="one_to_one")
    pair["slot"]=slot
    if p.empty:
        return pair.assign(matching_composite_start=False)
    assert not p.duplicated(["grid_id","forest_type"]).any()
    end=int(day(sif.period_end.iloc[0]))+1
    mapping=sif.set_index("grid_id").forest_map_year
    p=p.assign(evi_same_end=p.evi_period_end_exclusive.eq(end),gpp_same_end=p.gpp_period_end_exclusive.eq(end),
               same_map=p.forest_map_year.eq(p.grid_id.map(mapping)))
    assert not sif.forest_specific_observation.any()
    pair=pair.join(mixed_forest(p),on="grid_id",validate="one_to_one")
    mapped=pair.mapped_forest_fraction*pair.total_grid_area
    enough=pair.eligible_area.ge(.8*mapped)&mapped.gt(0)&pair.non_matching_map_area.eq(0)
    for name in ("individual_evi","individual_gpp","joint_evi","joint_gpp"):
        obs=pair[name+"_observed_area"]
        pair[name]=pair[name+"_mass"].div(obs).where(enough&obs.ge(.5*mapped))
        pair[name+"_mapped_forest_coverage"]=obs.div(mapped.where(mapped.gt(0)))
    pair["matching_composite_start"]=True
    return pair


def main():
    verify_frozen()
    grid=split_registry()
    DEST.mkdir(parents=True,exist_ok=True)
    coverage=[]; opened=[]
    for year in (2018,2019,2020):
        file=DEST/f"{year}.parquet"
        if file.exists():
            block=pd.read_parquet(file)
        else:
            p=pd.read_parquet(V3/f"year={year}"/"panel.parquet",columns=PANEL_COLUMNS)
            grouped={date:f for date,f in p.groupby("period_start",sort=False)}
            collected=[]
            locations=sorted((BASE/"sif_validation"/f"year={year}").glob("*.parquet"))
            assert locations
            for path in locations:
                f=pd.read_parquet(path,columns=SIF_COLUMNS)
                assert f.grid_id.is_unique and len(f)==len(grid)
                date=f.period_start.iloc[0]
                assert f.period_start.eq(date).all() and date==path.stem
                assert f.period_end.nunique()==1 and f.sif_units.nunique()==1
                valid=(f.eligible_within_2020_without_future_support_assumption
                    &~f.year_end_source_bound_not_explicit &f.sif_dc_valid_area_fraction.ge(.5)
                    &f.sif_dc_contributing_native_cells.gt(0))
                f["sif"]=f.sif_dc_area_weighted_mean.where(valid)
                composites=grouped.get(date,p.iloc[:0])
                slot=-1 if composites.empty else int(composites.slot.iloc[0])
                match=comparison(composites,f,grid,slot)
                match["year"]=year
                collected.append(match)
            block=pd.concat(collected,ignore_index=True)
            parquet_atomic(block,file)
        for key,sub in block.groupby("period_start",sort=True):
            item={"date":key,"year":year,"grid_rows":len(sub),"sif_finite":int(sub.sif.notna().sum()),
                  "period_end":sub.period_end.iloc[0],"coarse_product":sub.source_sha256.iloc[0]}
            for label in ("individual_evi","individual_gpp","joint_evi","joint_gpp"):
                item[label+"_common"]=int((sub.sif.notna()&sub[label].notna()).sum())
            coverage.append(item)
        opened.append(block[["grid_id","region","block_2","year","slot","sif",
                              "individual_evi","individual_gpp","joint_evi","joint_gpp"]])
        print("SIF_GRID_AUDIT",year,len(block),int(block.sif.notna().sum()),flush=True)
    whole=pd.concat(opened,ignore_index=True)
    whole=whole[whole.slot.ge(0)&whole.sif.notna()]
    match_keys=["grid_id","region","block_2","slot"]
    summary=[]
    for previous,latest in ((2018,2019),(2019,2020)):
        old=whole[whole.year.eq(previous)].drop(columns="year")
        next_=whole[whole.year.eq(latest)].drop(columns="year")
        current=old.merge(next_,on=match_keys,suffixes=("_previous","_current"),validate="one_to_one")
        current["sif_change"]=current.sif_current-current.sif_previous
        for label in ("individual_evi","individual_gpp","joint_evi","joint_gpp"):
            current[label+"_change"]=current[label+"_current"]-current[label+"_previous"]
            both=current[current[label+"_change"].notna()]
            stats=paired_stats(both,label)
            summary.append({"previous":previous,"latest":latest,"cohort":label,"region":"All",**stats})
            for region,rows in both.groupby("region"):
                summary.append({"previous":previous,"latest":latest,"cohort":label,"region":region,**paired_stats(rows,label)})
    cov=pd.DataFrame(coverage)
    out=pd.DataFrame(summary)
    assert len(cov)==123 and not out.empty and out.n.sum()>0
    cov.to_csv(DEST/"period_coverage.csv",index=False)
    out.to_csv(DEST/"adjacent_year_anomaly_agreement.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":int(cov.grid_rows.sum()),"periods":len(cov),
        "years":[2018,2019,2020],"native_sif_units":"mW m-2 nm-1 sr-1","same_calendar_only":True,
        "forest_specific_sif":False,"mixed_ecology_support":"At least 80% eligible mapped forest area and at least 50% observed mapped forest area. Weights use actual valid forest area.",
        "estimator":"Same grid, slot and metric across adjacent observed years; direction and Pearson of first differences, 599 2° block bootstrap resamples. Short record is an auxiliary agreement check.",
        "embargoed_targets_read":False,"provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    main()
