"""Compute the registered R02 GPP contrast on reserved times and blocks."""
import argparse
import json
import warnings
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from common import BASE, META, ROOT, days, date_strings, grids, json_atomic, parquet_atomic, require_frozen, sha
from confirmation_hydro import RUN, START, END, registration
from ecology import response_mask, phase_stat, mask_bits
from hydro import cvp_year

HIST = range(2003,2015)
FUTURE = range(2017,2021)
COLS = ["group_index","forest_map_year","eligible_at_map_year","gpp_daily_mean","joint_gpp_daily_mean",
        "gpp_valid_area_fraction","joint_gpp_valid_area_fraction","joint_evi_valid_area_fraction",
        "gpp_sufficient_valid_forest_area","joint_gpp_sufficient_valid_forest_area",
        "joint_evi_sufficient_valid_forest_area","joint_evi_observation_doy_min",
        "joint_evi_observation_doy_max","evi_analysis_period_end","gpp_period_end","period_start",
        "source_period_crosses_forest_map_switch","processing_calendar_complete"]


def mapping(grid):
    g=pd.read_parquet(META/"forest_group_registry.parquet")
    assert len(g)==47539 and g.group_index.is_unique
    assert not g.duplicated(["grid_id","forest_type"]).any()
    order=pd.MultiIndex.from_product([grid.grid_id,("natural","planted")])
    index=g.set_index(["grid_id","forest_type"]).group_index.reindex(order)
    return index.fillna(0).to_numpy(int).reshape(-1,2),index.isna().to_numpy().reshape(-1,2)


def eco_year(year, grid, scope):
    """Load paired anomalies' inputs without fitting on future observations."""
    home=RUN/"eco_cache"; home.mkdir(exist_ok=True)
    path=home/f"{scope}_{year}.npz"
    if path.exists():
        with np.load(path,allow_pickle=False) as f:
            assert np.array_equal(f["ids"],grid.grid_id)
            return {n:f[n] for n in f.files if n!="ids"}
    take,missing=mapping(grid)
    paths=sorted((BASE/"ecological_timeseries"/f"year={year}").glob("*.parquet"))
    assert len(paths)==46
    n=len(grid); y0=days(f"{year}-01-01")
    values=np.full((2,n,46,2),np.nan,np.float32)
    evi_dates=np.full((2,n,46,2),-1,np.int16)
    start=np.zeros(46,np.int16); end_gpp=start.copy(); end_evi=start.copy()
    eligibility=np.zeros((n,2),bool)

    def load(p):
        return pq.ParquetFile(p).read(columns=COLS,use_threads=False).to_pandas().sort_values("group_index")

    with ThreadPoolExecutor(max_workers=3) as pool:
        for left in range(0,46,3):
            for slot,f in enumerate(pool.map(load,paths[left:left+3]),start=left):
                assert len(f)==47539 and np.array_equal(f.group_index,np.arange(47539))
                assert f.processing_calendar_complete.all() and f.forest_map_year.eq(cvp_year(year)).all()
                for source,dest in [("period_start",start),("gpp_period_end",end_gpp),
                                    ("evi_analysis_period_end",end_evi)]:
                    assert f[source].nunique()==1
                    dest[slot]=int(days(f[source].iloc[0])-y0)
                assert start[slot]==slot*8
                eligible=f.eligible_at_map_year.to_numpy(bool)[take]&~missing
                if slot==0:
                    eligibility=eligible.copy()
                else:
                    assert np.array_equal(eligibility,eligible)
                eligible &= ~f.source_period_crosses_forest_map_switch.to_numpy(bool)[take]
                early=f.joint_evi_observation_doy_min.to_numpy(float)[take]-1
                late=f.joint_evi_observation_doy_max.to_numpy(float)[take]-1
                time=(early>=start[slot])&(late<=end_evi[slot])&(early<=late)
                evi_dates[0,:,slot]=np.where(time,early,-1)
                evi_dates[1,:,slot]=np.where(time,late,-1)
                gpp=eligible&f.gpp_sufficient_valid_forest_area.to_numpy(bool)[take]
                joint=(eligible&time&f.joint_gpp_sufficient_valid_forest_area.to_numpy(bool)[take]
                       &f.joint_evi_sufficient_valid_forest_area.to_numpy(bool)[take])
                for flag,col in [(gpp,"gpp_valid_area_fraction"),(joint,"joint_gpp_valid_area_fraction"),
                                 (joint,"joint_evi_valid_area_fraction")]:
                    assert (f[col].to_numpy()[take][flag]>=.5).all()
                values[0,:,slot]=np.where(gpp,f.gpp_daily_mean.to_numpy()[take],np.nan)
                values[1,:,slot]=np.where(joint,f.joint_gpp_daily_mean.to_numpy()[take],np.nan)
    payload={"values":values,"evi_dates":evi_dates,"start":start,"end_gpp":end_gpp,"end_evi":end_evi,
             "eligible":eligibility}
    tmp=path.with_suffix(".tmp.npz")
    np.savez(tmp,ids=grid.grid_id.to_numpy(dtype=str),**payload)
    tmp.replace(path)
    print("CONFIRMATION_ECO_INPUT",scope,year,len(grid),flush=True)
    return payload


def discovery_reference(grid):
    original=ROOT/"runs/discovery_observation_panel.npz"
    with np.load(original,allow_pickle=False) as f:
        assert np.array_equal(f["grid_ids"],grid.grid_id)
        assert f["version_sha"].item()==sha(META/"dataset_version.json")
        assert f["ecology_code_sha"].item()==sha(ROOT/"ecology.py")
        return f["arr_0"][:,1]  # [native/joint, GPP, year, grid, slot, forest type]


def fit_reference(values, exclude_year=None, no2014=False):
    years=np.asarray(list(HIST))
    keep=(years!=exclude_year)&((years!=2014) if no2014 else True)
    f=values[keep]
    observed=np.isfinite(f).all(axis=-1)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",category=RuntimeWarning)
        center=np.nanmedian(np.where(observed[...,None],f,np.nan),axis=0)
    return np.where((observed.sum(axis=0)>=4)[...,None],center,np.nan)


def event_cohorts(ledger):
    f=ledger.sort_values(["grid_id","dry_idx"]).copy()
    g=f.groupby("grid_id",sort=False)
    f["prev_stop"]=g.stop_idx.shift().fillna(0).astype(int)
    f=f[f.status.eq("accepted")&f.year.isin([*HIST,*FUTURE])].reset_index(drop=True)
    f=f[f.space_reserved|f.year.isin(FUTURE)].copy()
    f["comparison"]=np.select([~f.space_reserved,f.year.isin(HIST)],
                               ["temporal","space_calibrated"],default="joint_calibrated")
    y0=days(f.year.astype(str)+"-01-01"); yn=days((f.year+1).astype(str)+"-01-01")
    on=START[f.onset_idx]; crossing=START[f.dry_idx]; recovery=START[f.stop_idx]
    post=END[f.stop_idx]+1
    m=pd.DatetimeIndex(crossing.astype("datetime64[D]")).month
    f["enrollment"]=np.select([~m.isin(range(5,10)),(on-24<y0)|(post+48>yn)],
       ["dry_crossing_outside_may_sep","window_crosses_year_or_followup_boundary"],default="enrolled")
    f["preceding_dry_overlaps_pre_window"]=np.r_[START,END[-1]+1][f.prev_stop]>on-24
    f["pre_a"]=on-24-y0; f["pre_b"]=on-y0
    f["dry_a"]=crossing-y0; f["dry_b"]=np.minimum(crossing+32,recovery)-y0
    return f.reset_index(drop=True)


def metrics(events, grid, raw, center, joint, variant):
    row_ids=pd.Index(grid.grid_id).get_indexer(events.grid_id)
    assert (row_ids>=0).all()
    start=raw["start"]
    end=np.maximum(raw["end_gpp"],raw["end_evi"]) if joint else raw["end_gpp"]
    prediction=raw["values"][joint]-center
    result=[]
    for left in range(0,len(events),2048):
        rows=row_ids[left:left+2048]
        x=events.iloc[left:left+len(rows)].copy()
        y=prediction[rows]
        valid=np.isfinite(y).all(axis=-1)
        raw_good=np.isfinite(raw["values"][joint,rows]).all(axis=-1)
        early=raw["evi_dates"][0,rows].min(axis=-1) if joint else np.broadcast_to(start,valid.shape)
        late=raw["evi_dates"][1,rows].max(axis=-1) if joint else np.broadcast_to(end,valid.shape)
        x["both_types_eligible"]=raw["eligible"][rows].all(axis=1)
        for phase in ("dry","pre"):
            lo=x[phase+"_a"].to_numpy()[:,None]; hi=x[phase+"_b"].to_numpy()[:,None]
            temporal=response_mask(start,end,early,late,lo,hi)
            selected=temporal&valid
            mean,_,support=phase_stat(y,selected)
            x[phase+"_pf"]=1000*mean[:,1]
            x[phase+"_nf"]=1000*mean[:,0]
            x[phase+"_delta"]=x[phase+"_pf"]-x[phase+"_nf"]
            x[phase+"_mask"]=mask_bits(selected)
            x[phase+"_paired_periods"]=support
            x[phase+"_calendar_slots"]=((start>=lo)&(end<hi)).sum(axis=1)
            x[phase+"_qa_time_slots"]=(temporal&raw_good).sum(axis=1)
            x[phase+"_support"]=np.select(
                [~x.both_types_eligible,x[phase+"_calendar_slots"].lt(2),
                 x[phase+"_qa_time_slots"].lt(2),x[phase+"_paired_periods"].lt(2)],
                ["either_map_ineligible","insufficient_composite_calendar",
                 "insufficient_native_qa_or_time_support","insufficient_seasonal_baseline"],
                default="supported")
        x["effect"]=x.dry_delta-x.pre_delta
        keep=["hydro_event_id","grid_id","region","block_2","block_4","drought_type","year",
              "dry_pentads","preceding_dry_overlaps_pre_window","both_types_eligible","effect"]
        for phase in ("dry","pre"):
            keep.extend(phase+"_"+suffix for suffix in ("pf","nf","delta","mask","paired_periods",
                "calendar_slots","qa_time_slots","support"))
        x=x[keep];x["variant"]=variant
        assert not x.hydro_event_id.duplicated().any()
        result.append(x)
    return pd.concat(result,ignore_index=True) if result else pd.DataFrame()


def prepare():
    require_frozen();registration()
    all_grid=grids("all").reset_index(drop=True)
    held=all_grid[all_grid.space_reserved].reset_index(drop=True)
    for year in HIST:
        eco_year(year,held,"spatial")
    for year in FUTURE:
        eco_year(year,all_grid,"future")
    json_atomic(RUN/"eco_ready.json",{"historical_reference_years":list(HIST),
       "target_time_years":list(FUTURE),"internal_outcomes_read":False,
       "source_code_sha256":sha(ROOT/"confirmation_gpp.py")})


def outcomes():
    require_frozen();registration()
    assert (RUN/"hydro_ready.json").exists() and (RUN/"eco_ready.json").exists()
    all_grid=grids("all").reset_index(drop=True)
    held_ix=np.flatnonzero(all_grid.space_reserved)
    main_ix=np.flatnonzero(~all_grid.space_reserved)
    held=all_grid.iloc[held_ix].reset_index(drop=True)
    main=all_grid.iloc[main_ix].reset_index(drop=True)
    cohort=event_cohorts(pd.read_parquet(RUN/"tables/hydro_event_ledger.parquet"))
    parquet_atomic(cohort,RUN/"tables/cohorts.parquet")
    older_space=np.stack([eco_year(y,held,"spatial")["values"] for y in HIST],axis=1)
    older_main=discovery_reference(main)
    for split,grid,older,index,years in (
        ("temporal",main,older_main,main_ix,FUTURE),
        ("space_calibrated",held,older_space,held_ix,HIST),
        ("joint_calibrated",held,older_space,held_ix,FUTURE),
    ):
        for variant in ("median","no2014","joint"):
            joint=int(variant=="joint")
            fixed=None if split=="space_calibrated" else fit_reference(
                older[joint],no2014=variant=="no2014")
            for year in years:
                if variant=="no2014" and year==2014:
                    continue
                path=RUN/"tables/events"/split/variant/f"{year}.parquet"
                if path.exists():
                    continue
                e=cohort[cohort.comparison.eq(split)&cohort.enrollment.eq("enrolled")&cohort.year.eq(year)]
                ref=fixed if fixed is not None else fit_reference(older[joint],year,no2014=variant=="no2014")
                if split=="space_calibrated":
                    raw=eco_year(year,grid,"spatial")
                else:
                    raw=eco_year(year,all_grid,"future")
                    raw["values"]=raw["values"][:,index];raw["evi_dates"]=raw["evi_dates"][:,index]
                    raw["eligible"]=raw["eligible"][index]
                f=metrics(e,grid,raw,ref,joint,variant)
                if not len(f):
                    raise ValueError(f"No enrolled {split} events in {year}")
                parquet_atomic(f,path)
                print("CONFIRMATION_METRICS",split,variant,year,len(f),int(f.effect.notna().sum()),flush=True)
    json_atomic(RUN/"events_ready.json",{"status":"PASS","comparison_arms":3,
        "design_registration_sha256":sha(RUN/"registration.json"),
        "source_code_sha256":sha(ROOT/"confirmation_gpp.py")})


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("mode",choices=["prepare","outcomes"])
    {"prepare":prepare,"outcomes":outcomes}[cli.parse_args().mode]()
