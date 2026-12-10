"""Same-grid, same-calendar quiet-year comparator after R02 unblinding."""
import datetime as dt

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import ROOT, days, grids, json_atomic, parquet_atomic, sha
from completion_hydro import RUN, R02, START, END, register
from confirmation_report import evaluate

TARGET_YEARS=range(2017,2021)


def slot_mask(flags):
    return ((flags.astype(np.uint64)[:,None]>>np.arange(46,dtype=np.uint64))&1).astype(bool)


def phase_difference(values, pre, dry):
    xy=1000*(values[:,:,1].astype(float)-values[:,:,0].astype(float))
    return (np.where(dry,xy,0).sum(axis=1)/dry.sum(axis=1)
            -np.where(pre,xy,0).sum(axis=1)/pre.sum(axis=1))


def all_pentads_quiet(bad_prefix, start, stop):
    """Read count of missing or <=20 pentads inside each half-open index interval."""
    return bad_prefix[np.arange(len(start)),stop]==bad_prefix[np.arange(len(start)),start]


def comparator_masks(data, ranks, rows, year, f, pre, dry):
    y0=days(f"{year}-01-01")
    lo_pre=f.pre_a.to_numpy();hi_pre=f.pre_b.to_numpy()
    lo_dry=f.dry_a.to_numpy();hi_dry=f.dry_b.to_numpy()
    start=np.searchsorted(END,y0+lo_pre,side="left")
    stop=np.searchsorted(START,y0+hi_dry,side="left")
    offset=(year-1981)*73
    assert np.all((start>=offset)&(stop<=offset+73)&(start<stop))
    p=ranks[rows,offset:offset+73]
    bad=(~np.isfinite(p))|(p<=20)
    prefix=np.pad(bad.cumsum(axis=1),((0,0),(1,0)))
    quiet=all_pentads_quiet(prefix,start-offset,stop-offset)
    values=data["values"][0,rows]
    ok=np.isfinite(values).all(axis=-1)
    starts=data["start"];ends=data["end_gpp"]
    good_pre=(starts>=lo_pre[:,None])&(ends<hi_pre[:,None])&ok
    good_dry=(starts>=lo_dry[:,None])&(ends<hi_dry[:,None])&ok
    support=(~pre|good_pre).all(axis=1)&(~dry|good_dry).all(axis=1)
    return quiet,support,values


def analysis():
    register()
    assert (RUN/"hydro_complete.json").exists()
    table=RUN/"tables"
    grid=grids("all").reset_index(drop=True)
    loc=pd.Index(grid.grid_id)
    ranks=np.load(RUN/"fixed_ranks_through_2020.npy",mmap_mode="r",allow_pickle=False)
    assert ranks.shape==(len(grid),len(START))
    window=pd.read_parquet(R02/"tables/cohorts.parquet",
                             columns=["hydro_event_id","pre_a","pre_b","dry_a","dry_b"])
    arrays={}
    for year in TARGET_YEARS:
        with np.load(R02/"eco_cache"/f"future_{year}.npz",allow_pickle=False) as c:
            assert np.array_equal(c["ids"],grid.grid_id)
            arrays[year]={k:c[k] for k in ("values","start","end_gpp")}
    ledgers=[]; controls=[]
    for year in TARGET_YEARS:
        f=pd.read_parquet(R02/"tables/events/temporal/median"/f"{year}.parquet")
        f=f[f.effect.notna()].merge(window,on="hydro_event_id",validate="one_to_one")
        rows=loc.get_indexer(f.grid_id)
        assert (rows>=0).all()
        f["latitude"]=grid.latitude.to_numpy()[rows]
        f["longitude"]=grid.longitude.to_numpy()[rows]
        pre=slot_mask(f.pre_mask.to_numpy());dry=slot_mask(f.dry_mask.to_numpy())
        assert (pre.sum(axis=1)>=2).all() and (dry.sum(axis=1)>=2).all()
        f["target_raw"]=phase_difference(arrays[year]["values"][0,rows],pre,dry)
        f["quiet_candidates"]=0;f["matched_years"]=0
        f["control_sum"]=0.
        for alt in TARGET_YEARS:
            if alt==year:
                continue
            quiet,supported,v=comparator_masks(arrays[alt],ranks,rows,alt,f,pre,dry)
            eligible=quiet&supported
            f["quiet_candidates"]+=quiet
            f["matched_years"]+=eligible
            delta=phase_difference(v,pre,dry)
            f["control_sum"]+=np.where(eligible,delta,0)
            controls.append(pd.DataFrame({"hydro_event_id":f.hydro_event_id,"year":year,"control_year":alt,
                "window_above20_and_complete":quiet,"matched_slot_qa":supported,"used":eligible,
                "control_raw_change":np.where(eligible,delta,np.nan)}))
        f["control_raw_change"]=f.control_sum/f.matched_years.replace(0,np.nan)
        f["event_minus_quiet_change"]=f.target_raw-f.control_raw_change
        ledgers.append(f.drop(columns="control_sum"))
        print("R03_QUIET_CONTROL_YEAR",year,len(f),int(f.matched_years.gt(0).sum()),flush=True)
    result=pd.concat(ledgers,ignore_index=True)
    assert result.hydro_event_id.is_unique
    ledger=pd.concat(controls,ignore_index=True)
    assert not ledger.duplicated(["hydro_event_id","control_year"]).any()
    parquet_atomic(result,table/"quiet_window_events.parquet")
    parquet_atomic(ledger,table/"quiet_window_attempts.parquet")
    paired=result[result.matched_years.gt(0)]
    subgroups=[("all",paired),("clean_pre",paired[~paired.preceding_dry_overlaps_pre_window]),
               *[(f"year:{k}",x) for k,x in paired.groupby("year")]]
    effects=[]
    for name,g in subgroups:
        for ep in ("target_raw","control_raw_change","event_minus_quiet_change","effect"):
            for block in ("block_2","block_4"):
                effects.append((name,ep,block,*evaluate(g,ep,block)))
    effect=pd.DataFrame(effects,columns=["stratum","outcome","block","events","grids","blocks","estimate","lo95","hi95"])
    effect.to_csv(table/"quiet_window_effects.csv",index=False)
    no_match=result[result.matched_years.eq(0)]
    balance=[]
    for feature in ("dry_pentads","latitude","longitude"):
        a,b=paired[feature],no_match[feature]
        scale=np.sqrt((a.var()+b.var())/2)
        balance.append((feature,len(a),len(b),a.mean(),b.mean(),(a.mean()-b.mean())/scale if scale>0 else np.nan))
    pd.DataFrame(balance,columns=["feature","matched","unmatched","mean_matched","mean_unmatched",
                 "standardized_mean_difference"]).to_csv(table/"quiet_window_target_selection.csv",index=False)
    meta={"status":"PASS","exploratory_after_confirmation":True,
          "target_events":len(result),"events_with_quiet_candidate":int(result.quiet_candidates.gt(0).sum()),
          "matched_events":len(paired),"matched_distinct_grids":paired.grid_id.nunique(),
          "quiet_event_year_pairs":int(paired.matched_years.sum()),"code_sha256":sha(ROOT/"completion_placebo.py")}
    focus=effect[effect.stratum.eq("all")&effect.block.eq("block_2")]
    pl=focus.dropna(subset=["lo95","hi95"])
    fig,ax=plt.subplots(figsize=(8,3.2),layout="constrained")
    ax.axvline(0,color="0.5",ls="--")
    ax.errorbar(pl.estimate,np.arange(len(pl)),xerr=np.maximum(
        0,np.vstack([pl.estimate-pl.lo95,pl.hi95-pl.estimate])),fmt="o",color="#276b73",capsize=3)
    labels={"target_raw":"Drought: raw change","control_raw_change":"Quiet year: raw change",
            "event_minus_quiet_change":"Drought minus quiet year","effect":"Drought: historical baseline"}
    ax.set_yticks(np.arange(len(pl)),[labels[x] for x in pl.outcome])
    ax.invert_yaxis();ax.set_xlabel("Change in PF − NF GPP (g C m⁻² day⁻¹)")
    ax.set_title("Same grid and composite slots · 95% spatial-block bootstrap")
    fig.savefig(RUN/"figures/quiet_year_comparison.png",dpi=180)
    plt.close(fig)
    json_atomic(RUN/"quiet_complete.json",meta)
    print("R03_QUIET_COMPLETE",meta,flush=True)


if __name__=="__main__":
    analysis()
