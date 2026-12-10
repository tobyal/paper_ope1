"""Matched PF/NF ecology on frozen observations, with explicit phase support."""
import argparse
import warnings
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from common import BASE, META, ROOT, days, date_strings, require_frozen, parquet_atomic, json_atomic, grids, sha
from hydro import START, END, cvp_year

YEARS = range(2003, 2015)
VARIANTS = ("median", "mean", "no2014", "joint")
TYPES = ("natural", "planted")
METRICS = ("evi", "gpp")
COLS = [
    "group_index", "forest_map_year", "eligible_at_map_year", "target_area_m2",
    "historical_stability_fraction", "source_period_crosses_forest_map_switch",
    "evi_weighted_mean", "gpp_daily_mean", "joint_evi_weighted_mean", "joint_gpp_daily_mean",
    "evi_sufficient_valid_forest_area", "gpp_sufficient_valid_forest_area",
    "joint_evi_sufficient_valid_forest_area", "joint_gpp_sufficient_valid_forest_area",
    "evi_valid_area_fraction", "gpp_valid_area_fraction", "joint_evi_valid_area_fraction",
    "joint_gpp_valid_area_fraction", "evi_observation_doy_min", "evi_observation_doy_max",
    "joint_evi_observation_doy_min", "joint_evi_observation_doy_max",
    "period_start", "evi_analysis_period_end", "gpp_period_end", "processing_calendar_complete",
]


def panel(grid):
    groups = pd.read_parquet(META / "forest_group_registry.parquet")
    assert len(groups) == 47539 and groups.group_index.is_unique
    assert not groups.duplicated(["grid_id","forest_type"]).any()
    key = pd.MultiIndex.from_product([grid.grid_id, TYPES])
    mapping = groups.set_index(["grid_id","forest_type"]).group_index.reindex(key)
    missing = mapping.isna().to_numpy().reshape(-1,2)
    take = mapping.fillna(0).to_numpy(int).reshape(-1,2)
    shape = (len(YEARS), len(grid), 46, 2)
    actual = np.full((2,2,*shape), np.nan, dtype=np.float32)
    frac = np.zeros_like(actual)
    lo = np.full((2,*shape), -1, dtype=np.int16)
    hi = np.full_like(lo,-1)
    eligibility = np.zeros((len(YEARS),len(grid),2), bool)
    target_area = np.full(eligibility.shape,np.nan)
    historical_stability = np.full(eligibility.shape,np.nan)
    calendar = []
    slot_starts = np.zeros((len(YEARS),46),dtype=np.int16)
    slot_ends = np.zeros((2,len(YEARS),46),dtype=np.int16)

    with ThreadPoolExecutor(max_workers=3) as pool:
        for yi, year in enumerate(YEARS):
            paths = sorted((BASE/"ecological_timeseries"/f"year={year}").glob("*.parquet"))
            assert len(paths)==46
            def read(path):
                frame = pq.ParquetFile(path).read(columns=COLS,use_threads=False).to_pandas()
                return frame.sort_values("group_index")
            for slot in range(46):
                if slot%3 == 0:
                    read_batch = pool.map(read,paths[slot:slot+3])
                f = next(read_batch)
                assert len(f) == len(groups) and np.array_equal(f.group_index,np.arange(len(groups)))
                assert f.processing_calendar_complete.all() and f.forest_map_year.eq(cvp_year(year)).all()
                start = int(days(f.period_start.iloc[0]) - days(f"{year}-01-01"))
                evi_end = int(days(f.evi_analysis_period_end.iloc[0])-days(f"{year}-01-01"))
                gpp_end = int(days(f.gpp_period_end.iloc[0])-days(f"{year}-01-01"))
                assert start==slot*8 and all(f[c].nunique()==1 for c in
                    ["period_start","evi_analysis_period_end","gpp_period_end"])
                slot_starts[yi,slot]=start
                slot_ends[:,yi,slot]=[evi_end,gpp_end]
                calendar.append((year,slot+1,f.period_start.iloc[0],f.evi_analysis_period_end.iloc[0],
                                 f.gpp_period_end.iloc[0]))
                eligible = f.eligible_at_map_year.to_numpy(bool)[take] & ~missing
                if slot==0:
                    eligibility[yi] = eligible
                    target_area[yi] = np.where(eligible,f.target_area_m2.to_numpy()[take],np.nan)
                    historical_stability[yi] = np.where(
                        eligible,f.historical_stability_fraction.to_numpy()[take],np.nan)
                else:
                    assert np.array_equal(eligibility[yi],eligible)
                eligible &= ~f.source_period_crosses_forest_map_switch.to_numpy(bool)[take]
                for joint in range(2):
                    prefix = "joint_" if joint else ""
                    nd_lo = f[prefix+"evi_observation_doy_min"].to_numpy(float)[take]-1
                    nd_hi = f[prefix+"evi_observation_doy_max"].to_numpy(float)[take]-1
                    doy_ok = (nd_lo>=start)&(nd_hi<=evi_end)&(nd_lo<=nd_hi)
                    lo[joint,yi,:,slot] = np.where(doy_ok,nd_lo,-1)
                    hi[joint,yi,:,slot] = np.where(doy_ok,nd_hi,-1)
                    for mi,(metric,field) in enumerate(zip(METRICS,["weighted_mean","daily_mean"])):
                        field = prefix+metric+"_"+field
                        support = f[prefix+metric+"_valid_area_fraction"].to_numpy(float)[take]
                        good = eligible & f[prefix+metric+"_sufficient_valid_forest_area"].to_numpy(bool)[take]
                        assert np.all(support[good]>=.5)
                        if mi==0:
                            good &= doy_ok
                        frac[joint,mi,yi,:,slot] = np.where(eligible,support,0)
                        actual[joint,mi,yi,:,slot] = np.where(good,f[field].to_numpy(float)[take],np.nan)
            print("ECOLOGY_PANEL_YEAR",year,flush=True)
    jointly_supported = np.isfinite(actual[1]).all(axis=(0,4))
    actual[1] = np.where(jointly_supported[None,...,None],actual[1],np.nan)
    return actual, frac, lo, hi, eligibility, target_area, historical_stability, slot_starts, slot_ends, calendar


def prepare_panel():
    require_frozen()
    grid=grids("discovery")
    dest=ROOT/"runs"/"discovery_observation_panel.npz"
    tmp=dest.with_name(dest.stem+".tmp.npz")
    dest.parent.mkdir(exist_ok=True)
    arrays=panel(grid)
    np.savez(tmp,*[np.asarray(x) for x in arrays],grid_ids=grid.grid_id.to_numpy(dtype=str),
             version_sha=sha(META/"dataset_version.json"), ecology_code_sha=sha(ROOT/"ecology.py"))
    tmp.replace(dest)
    print("OBSERVATION_PANEL_CACHED",dest.stat().st_size,flush=True)


def cached_panel(grid):
    path=ROOT/"runs"/"discovery_observation_panel.npz"
    if not path.exists():
        return panel(grid)
    with np.load(path,allow_pickle=False) as data:
        if (data["version_sha"].item()!=sha(META/"dataset_version.json")
            or data["ecology_code_sha"].item()!=sha(ROOT/"ecology.py")):
            raise RuntimeError("Observation cache version or producer changed")
        index=pd.Index(data["grid_ids"]).get_indexer(grid.grid_id)
        if (index<0).any():
            raise ValueError("Requested grid is outside discovery observation cache")
        keep = len(index)==len(data["grid_ids"]) and np.array_equal(index,np.arange(len(index)))
        arrays=[]
        for i,axis in enumerate([3,3,2,2,1,1,1,None,None,None]):
            matrix=data[f"arr_{i}"]
            arrays.append(matrix if axis is None or keep else np.take(matrix,index,axis=axis))
        return arrays


def response_mask(start, end, obs_min, obs_max, bound_lo, bound_hi):
    """Half-open requested phase, inclusive source end and observation dates."""
    return ((start>=bound_lo)&(end<bound_hi)&(obs_min>=bound_lo)
            &(obs_max<bound_hi)&(obs_min<=obs_max))


def baseline(data, year, variant):
    years = np.array(list(YEARS))
    training = data[(years != year) & ((years != 2014) if variant=="no2014" else True)]
    paired = np.isfinite(training).all(axis=-1)
    same = np.where(paired[...,None],training,np.nan)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",category=RuntimeWarning)
        center = np.nanmean(same,axis=0) if variant=="mean" else np.nanmedian(same,axis=0)
    return np.where((paired.sum(axis=0)>=4)[...,None],center,np.nan), paired.sum(axis=0)


def cohorts(hydro):
    h = hydro.sort_values(["grid_id","dry_idx"]).copy()
    group = h.groupby("grid_id",sort=False)
    h["prev_stop"] = group.stop_idx.shift().fillna(0).astype(int)
    h["next_dry"] = group.dry_idx.shift(-1).fillna(len(START)).astype(int)
    h["next_onset"] = group.onset_idx.shift(-1).fillna(-1).astype(int)
    h = h[h.year.between(2003,2014) & h.status.eq("accepted")].reset_index(drop=True)
    y0 = days(h.year.astype(str)+"-01-01")
    yn = days((h.year+1).astype(str)+"-01-01")
    on = START[h.onset_idx]
    dry = START[h.dry_idx]
    dry_end = START[h.stop_idx]
    # The hydrological transition is located only to a pentad.
    post = END[h.stop_idx]+1
    next_idx = np.where(h.next_onset>=0,h.next_onset,h.next_dry)
    next_start = np.r_[START,END[-1]+1][next_idx]
    status = np.select(
        [~pd.DatetimeIndex(dry.astype("datetime64[D]")).month.isin(range(5,10)),
         (on-24<y0)|(post+48>yn), next_start < dry],
        ["dry_crossing_outside_may_sep","window_crosses_year_or_followup_boundary","overlapping_candidate"],
        default="enrolled",
    )
    h["cohort_status"] = status
    h["preceding_dry_overlaps_pre_window"] = np.r_[START,END[-1]+1][h.prev_stop] > on-24
    h["followup_truncated_by_repeat"] = next_start < post+48
    h["pre_a"] = on-24-y0; h["pre_b"] = on-y0
    h["dry_a"] = dry-y0; h["dry_b"] = np.minimum(dry+32,dry_end)-y0
    h["post_a"] = post-y0; h["post_b"] = np.minimum(post+48,next_start)-y0
    return h


def mask_bits(mask):
    return (mask.astype(np.uint64) << np.arange(mask.shape[1],dtype=np.uint64)).sum(axis=1)


def phase_stat(values, valid):
    n = valid.sum(axis=1)
    total = np.where(valid[...,None],values,0).sum(axis=1)
    mean = np.divide(total,n[:,None],out=np.full(total.shape,np.nan),where=n[:,None]>=2)
    peak = np.where(valid[...,None],values,np.inf).min(axis=1)
    return mean, np.where(n[:,None]>=2,peak,np.nan), n


def recovery(anomaly, mask, start, end, post_a, post_b, repeat, adverse):
    """Observation-interval brackets and support-limited censoring for one type."""
    lower = np.full(len(mask),np.nan)
    upper = lower.copy()
    censor_day = lower.copy()
    reason = np.full(len(mask),"not_negative_dry_mean",dtype=object)
    reason[np.isnan(adverse)] = "dry_mean_unavailable"
    for j in np.flatnonzero(adverse<0):
        ids = np.flatnonzero(mask[j])
        eligible_slots = np.flatnonzero((start>=post_a[j])&(end<post_b[j]))
        if not ids.size:
            reason[j] = "repeat_before_observed_post" if repeat[j] else "post_support_missing"
            censor_day[j] = post_a[j]
            continue
        # A missing early or internal composite can conceal an earlier recovery.
        contiguous = np.flatnonzero(eligible_slots[0]+np.arange(len(ids))!=ids)
        observed = ids[:contiguous[0]] if contiguous.size else ids
        nonnegative = anomaly[j,observed]>=0
        found = np.flatnonzero(nonnegative[:-1]&nonnegative[1:]) if observed.size>=2 else []
        if len(found):
            k = int(found[0])
            previous_negative = np.flatnonzero(~nonnegative[:k])
            lower[j] = start[observed[previous_negative[-1]]] if previous_negative.size else post_a[j]
            upper[j] = end[observed[k]]
            reason[j] = "two_consecutive_nonnegative"
        else:
            censor_day[j] = end[observed[-1]] if observed.size else post_a[j]
            gap = len(observed)<len(eligible_slots)
            reason[j] = "observation_gap" if gap else ("repeat_drought" if repeat[j] else "48_day_window")
    return lower,upper,censor_day,reason


def analyze(stage):
    require_frozen()
    dest = ROOT/"runs"/stage/"tables"
    assert (dest/"hydro_complete.json").exists(), "Hydrology stage must finish first"
    grid = pd.read_parquet(dest/"grid_cohort.parquet")
    h = cohorts(pd.read_parquet(dest/"hydro_events.parquet"))
    parquet_atomic(h,dest/"eco_candidate_cohorts.parquet")
    active = h[h.cohort_status.eq("enrolled")].copy()
    (actual, frac, lo, hi, eligibility, target_area, stability, starts, ends, dates) = cached_panel(grid)
    pd.DataFrame(dates,columns=["year","slot","period_start","evi_analysis_period_end","gpp_period_end"]).to_csv(
        dest/"ecology_source_period_calendar.csv",index=False)
    all_flows = []
    for yi,year in enumerate(YEARS):
        e = active[active.year.eq(year)].reset_index(drop=True)
        row_ids = pd.Index(grid.grid_id).get_indexer(e.grid_id)
        assert (row_ids>=0).all()
        start_day = int(days(f"{year}-01-01"))
        s = starts[yi]
        for variant in VARIANTS:
            if year == 2014 and variant=="no2014":
                continue
            joint = int(variant=="joint")
            path = dest/"ecological_response_events"/f"variant={variant}"/f"year={year}.parquet"
            frames = []
            for mi,metric in enumerate(METRICS):
                centers, baseline_n = baseline(actual[joint,mi],year,variant)
                obs = actual[joint,mi,yi]-centers
                time_end = ends[mi,yi]
                for left in range(0,len(e),2048):
                    rows = row_ids[left:left+2048]
                    chunk = e.iloc[left:left+len(rows)]
                    y = obs[rows]
                    if mi==0 or joint:
                        obs_min = lo[joint,yi,rows].min(axis=-1)
                        obs_max = hi[joint,yi,rows].max(axis=-1)
                    else:
                        obs_min = np.broadcast_to(s,(len(rows),46))
                        obs_max = np.broadcast_to(time_end,(len(rows),46))
                    if joint:
                        # Both metrics must share common phase membership and valid cells.
                        pair_good = np.isfinite(actual[joint,:,yi][:,rows]).all(axis=(0,3))
                        combined_end = ends[:,yi].max(axis=0)
                    else:
                        pair_good = np.isfinite(actual[joint,mi,yi,rows]).all(axis=-1)
                        combined_end = time_end
                    valid_pair = pair_good & np.isfinite(y).all(axis=-1)
                    result = {}
                    for phase in ("pre","dry","post"):
                        start = chunk[phase+"_a"].to_numpy()[:,None]
                        end = chunk[phase+"_b"].to_numpy()[:,None]
                        temporal = response_mask(s,combined_end,obs_min,obs_max,start,end)
                        valid = temporal & valid_pair
                        mean, peak, n = phase_stat(y,valid)
                        result[phase] = (mean,peak,n,valid,temporal)
                    dry_mask = result["dry"][3]
                    post_mask = result["post"][3]
                    support_days = (dry_mask*(time_end-s+1)).sum(axis=1)
                    for ti,forest in enumerate(TYPES):
                        out = chunk[["hydro_event_id","grid_id","region","block_2","block_4","year",
                                     "drought_type","dry_pentads","speed_pp_per_pentad",
                                     "reference_annual_precip_mm","first_dry_vpd_kpa",
                                     "first_dry_temperature_c","post_20ish_day_precip_mm",
                                     "preceding_dry_overlaps_pre_window",
                                     "followup_truncated_by_repeat"]].copy()
                        out["forest_type"]=forest
                        out["metric"]=metric
                        out["forest_map_year"]=cvp_year(year)
                        out["eligible_at_map"]=eligibility[yi,rows,ti]
                        out["target_area_m2"]=target_area[yi,rows,ti]
                        out["historical_stability_fraction"]=stability[yi,rows,ti]
                        out["same_grid_eligible_pair"]=eligibility[yi,rows].all(axis=1)
                        for phase,(mean,peak,n,mask,temporal) in result.items():
                            out[phase+"_anomaly"]=mean[:,ti]
                            out[phase+"_min_anomaly"]=peak[:,ti]
                            out[phase+"_paired_periods"]=n
                            out[phase+"_valid_slot_bits"]=mask_bits(mask)
                            out[phase+"_calendar_slots"]=((s>=chunk[phase+"_a"].to_numpy()[:,None])
                                &(combined_end<chunk[phase+"_b"].to_numpy()[:,None])).sum(axis=1)
                            out[phase+"_qa_time_slots"]=(temporal&pair_good).sum(axis=1)
                            out[phase+"_window_start"]=date_strings(start_day+chunk[phase+"_a"])
                            out[phase+"_window_end_exclusive"]=date_strings(start_day+chunk[phase+"_b"])
                        out["dry_composite_days"]=support_days
                        out["dry_min_baseline_years"]=np.where(dry_mask,baseline_n[rows],100).min(axis=1)
                        out.loc[out.dry_paired_periods.eq(0),"dry_min_baseline_years"]=np.nan
                        f = frac[joint,mi,yi,rows,:,ti]
                        out["dry_mean_valid_area_fraction"]=np.where(dry_mask,f,0).sum(axis=1)/np.maximum(1,dry_mask.sum(axis=1))
                        out.loc[out.dry_paired_periods.eq(0),"dry_mean_valid_area_fraction"]=np.nan
                        if mi==0:
                            out["dry_evi_first_obs_doy"]=np.where(dry_mask,lo[joint,yi,rows,:,ti]+1,1000).min(axis=1)
                            out["dry_evi_last_obs_doy"]=np.where(dry_mask,hi[joint,yi,rows,:,ti]+1,-1).max(axis=1)
                            out.loc[out.dry_paired_periods.eq(0),["dry_evi_first_obs_doy","dry_evi_last_obs_doy"]]=np.nan
                        out["dry_observed_gpp_anomaly_kgC_m2"] = (
                            np.where(dry_mask,y[:,:,ti]*(time_end-s+1),0).sum(axis=1)
                            if mi==1 else np.nan)
                        out.loc[out.dry_paired_periods.lt(2),"dry_observed_gpp_anomaly_kgC_m2"]=np.nan
                        lower,upper,censor,reason = recovery(y[:,:,ti],post_mask,s,combined_end,
                            chunk.post_a.to_numpy(),chunk.post_b.to_numpy(),chunk.followup_truncated_by_repeat.to_numpy(),
                            result["dry"][0][:,ti])
                        out["eco_recovery_lower_days_from_post_start"]=lower-chunk.post_a.to_numpy()
                        out["eco_recovery_upper_days_from_post_start"]=upper-chunk.post_a.to_numpy()
                        out["eco_censor_days_from_post_start"]=censor-chunk.post_a.to_numpy()
                        out["eco_recovery_status"]=reason
                        out["dry_support_status"]=np.select(
                            [~out.same_grid_eligible_pair,out.dry_calendar_slots.lt(2),
                             out.dry_qa_time_slots.lt(2),out.dry_paired_periods.lt(2)],
                            ["either_map_ineligible","insufficient_composite_calendar",
                             "insufficient_native_qa_or_time_support","insufficient_seasonal_baseline"],
                            default="analyzable")
                        frames.append(out)
            if frames:
                outcome = pd.concat(frames,ignore_index=True)
                assert not outcome.duplicated(["hydro_event_id","metric","forest_type"]).any()
                parquet_atomic(outcome,path)
                flow = (outcome[outcome.forest_type.eq("natural")]
                        .groupby(["metric","dry_support_status"],as_index=False).size())
                flow["variant"]=variant; flow["year"]=year
                all_flows.append(flow)
            print("ECOLOGY_EVENT_RESULTS",stage,year,variant,len(e),flush=True)
    pd.concat(all_flows,ignore_index=True).to_csv(dest/"ecology_observation_flow.csv",index=False)
    json_atomic(dest/"ecology_complete.json",{"stage":stage,"hydro_events_considered":len(h),
       "enrolled_events":len(active),"confirmation_outcomes_read":0,"eco_years":[2003,2014]})


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("stage",choices=["pilot","discovery","prepare"])
    stage = cli.parse_args().stage
    prepare_panel() if stage=="prepare" else analyze(stage)
