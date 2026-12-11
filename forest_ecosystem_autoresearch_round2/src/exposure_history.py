"""Pre-onset dose, previous exposure, and observed prior disturbance."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .common import BASE, CFG, OPENED, PRIOR, ROOT, cvp_year, day, parquet_atomic, provenance, save_json, split_registry
from .hydro import END, START, V1, WIDTH
from .panel import annual_attributes

OUT=ROOT/"data_derived/A05_prior_exposures"
INTERVALS=(30,90,180,365)


def cumulative_integral(series, indices, boundaries, start, widths):
    valid=np.isfinite(series)
    d=np.where(valid,np.maximum(20-series,0),0)
    deficit=np.r_[0.,np.cumsum(d*widths)]
    valid_days=np.r_[0,np.cumsum(valid*widths)]
    frac=boundaries-start[indices]
    return deficit[indices]+frac*d[indices], valid_days[indices]+frac*valid[indices]


def history(rank,ledger,grid):
    result=[]
    for ident,loc in ledger.groupby("grid_id",sort=False).indices.items():
        events=ledger.iloc[loc].copy()
        local=rank[grid.get_loc(ident),:]
        t=events.onset_idx.to_numpy(int)
        start=START[t]
        prefix,observed=cumulative_integral(local,t,start,START,WIDTH)
        for duration in INTERVALS:
            before=start-duration
            left=np.searchsorted(START,before,side="right")-1
            legal=left>=0
            pre,valid_days=cumulative_integral(local,np.maximum(left,0),before,START,WIDTH)
            cover=np.where(legal,observed-valid_days,0)
            events[f"rootzone_prior_{duration}d_valid_days"]=cover
            events[f"rootzone_prior_{duration}d_deficit_pp_days"]=np.where(cover==duration,prefix-pre,np.nan)
        stop=events.stop_idx.to_numpy()
        earlier_stop=np.r_[-1,stop[:-1]]
        prior_idx=np.maximum(earlier_stop-1,0)
        rec=END[prior_idx]
        elapsed=start-rec
        assert ((earlier_stop<0)|(elapsed>=0)).all()
        events["days_since_preceding_observed_low_spell_end"]=np.where(earlier_stop>=0,elapsed,np.nan)
        events["first_observed_in_accepted_ledger"]=earlier_stop<0
        events["previous_completed_events_365d"]=np.arange(len(events))-np.searchsorted(END[stop-1],start-365,side="right")
        assert events.previous_completed_events_365d.ge(0).all()
        result.append(events)
    return pd.concat(result,ignore_index=True)


def prior_disturbance(y,f,all_groups):
    ident=pd.Index(f.grid_id)
    possible=all_groups[all_groups.grid_id.isin(ident)]
    context=annual_attributes(y,possible)
    out=possible[["grid_id","group_index","forest_type"]].merge(
        context[["prior_loss_fraction","prior_jun_sep_fire_monthly_fraction_sum"]],
        left_on="group_index",right_index=True,validate="one_to_one")
    out=out.merge(f[["grid_id","hydro_event_id","onset_idx"]],on="grid_id",validate="many_to_many")
    assert not out.duplicated(["hydro_event_id","forest_type"]).any()
    out["prior_period_year"]=y-1
    out["event_year"]=y
    return out


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    grid=split_registry()
    k=CFG["water"]["reference_fixed"]
    rank=np.load(V1/"ranks"/f"rootzone_{k[0]}_{k[1]}.npy",mmap_mode="r").reshape(len(grid),-1)
    ledger=pd.read_parquet(PRIOR/"runs/completion_r03/tables/hydro_events_fixed.parquet",
        columns=["hydro_event_id","grid_id","onset_idx","dry_idx","stop_idx","status","drought_type","year","region"])
    accepted=ledger[ledger.status.eq("accepted")].sort_values(["grid_id","onset_idx"])
    assert accepted.hydro_event_id.is_unique
    results=[]
    for index,partition in enumerate(np.array_split(grid.grid_id.to_numpy(),12)):
        dst=OUT/f"bucket={index}/exposure.parquet"
        if not dst.exists():
            out=history(rank,accepted[accepted.grid_id.isin(partition)],pd.Index(grid.grid_id))
            parquet_atomic(out,dst)
        else:
            out=pd.read_parquet(dst)
        results.append(out)
        print("A05_HYDRO_HISTORY_BUCKET",index,len(out),flush=True)
    stats=pd.concat(results,ignore_index=True)
    vals=["days_since_preceding_observed_low_spell_end","previous_completed_events_365d",
          *[f"rootzone_prior_{d}d_deficit_pp_days" for d in INTERVALS]]
    counts=stats.groupby(["year","region","drought_type"],observed=True)[vals].agg(["size","count","mean"])
    counts.columns=["_".join(col) for col in counts.columns]
    counts.reset_index().to_csv(OUT/"water_history_summary.csv",index=False)
    for sub in ("water_30_90_180_365","previous_events","repeated_events"):
        save_json(ROOT/"runs/A05"/sub/"receipt.json",{"status":"PASS","rows":len(stats),
            "mode":"Accepted rootzone event ledger and complete prior water exposure; first observed may be left-censored.",
            "artifact":"data_derived/A05_prior_exposures/water_history_summary.csv",
            "provenance":provenance([Path(__file__)])})
    from .common import groups
    group=groups(grid)
    count=[]
    for year in OPENED:
        f=stats[stats.year.eq(year)]
        out=prior_disturbance(year,f,group)
        parquet_atomic(out,OUT/f"year={year}/prior_disturbance.parquet")
        count.append({"year":year,"rows":len(out),
             "valid_loss":int(out.prior_loss_fraction.notna().sum()),
             "valid_fire":int(out.prior_jun_sep_fire_monthly_fraction_sum.notna().sum())})
    pd.DataFrame(count).to_csv(OUT/"prior_disturbance_coverage.csv",index=False)
    save_json(ROOT/"runs/A05/prior_fire_loss/receipt.json",{"status":"PASS","rows":sum(r["rows"] for r in count),
        "coverage":count,"semantics":"Previous calendar year only; June–September valid fire fractions and annual loss. Absent or unaccepted support remains missing.",
        "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    main()
