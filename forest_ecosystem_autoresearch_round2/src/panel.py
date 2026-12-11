"""Frozen native ecological panel and strict same-calendar forest pair views."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .common import (BASE, DERIVED, OPENED, ROOT, cvp_year, day, ecology_files, groups,
                     parquet_atomic, provenance, save_json, sha, split_registry, verify_frozen)
from .hydro import END, FIELDS, START, WIDTH, read_year

V3=DERIVED/"V3_PANEL"
V4=DERIVED/"V4_PAIR"
RAW=["group_index","grid_id","forest_type","forest_map_year","eligible_at_map_year","target_area_m2",
     "historical_stability_fraction","mapped_forest_fraction","period_start","period_end",
     "gpp_period_end","gpp_period_days","evi_analysis_period_end","evi_source_period_end",
     "evi_observation_doy_min","evi_observation_doy_max","joint_evi_observation_doy_min",
     "joint_evi_observation_doy_max","source_period_crosses_forest_map_switch",
     "source_period_crosses_calendar_year","processing_calendar_complete",
     "evi_weighted_mean","gpp_daily_mean","joint_evi_weighted_mean","joint_gpp_daily_mean",
     "joint_evi_sufficient_valid_forest_area","joint_gpp_sufficient_valid_forest_area",
     "evi_sufficient_valid_forest_area","gpp_sufficient_valid_forest_area",
     "evi_valid_area_fraction","gpp_valid_area_fraction","joint_evi_valid_area_fraction",
     "joint_gpp_valid_area_fraction","evi_source_observation_present","gpp_source_observation_present"]
OBS={"evi":"evi_weighted_mean","gpp":"gpp_daily_mean",
     "joint_evi":"joint_evi_weighted_mean","joint_gpp":"joint_gpp_daily_mean"}
TERRAIN=["elevation_mean","slope_mean","elevation_valid_fraction","slope_valid_fraction"]
LANDCOVER=["lc_1_share_of_valid_area","lc_2_share_of_valid_area","lc_3_share_of_valid_area",
           "lc_4_share_of_valid_area","lc_5_share_of_valid_area","classified_valid_fraction"]


def overlap_weights(start,stop,left,right):
    """Overlap days of half-open intervals, without inventing daily truth."""
    return np.maximum(0,np.minimum(right[:,None],stop[None,:])-np.maximum(left[:,None],start[None,:]))


def weather_for_periods(year, starts, ends, grid, cache):
    ii=np.arange((year-1981)*73,(year-1980)*73)
    additional=None
    if (ends>END[ii[-1]]).any() and year<2020:
        additional=read_year(year+1,grid)
        ii=np.r_[ii,np.arange((year-1980)*73,(year-1979)*73)]
    weights=overlap_weights(starts,ends,START[ii],END[ii])
    supported=weights.sum(axis=0)==ends-starts
    if year<2020:
        assert supported.all()
    with np.load(cache,allow_pickle=False) as f:
        assert np.array_equal(f["grid_id"],grid.grid_id)
        values=f["values"];shallow=f["shallow"]
    if additional:
        with np.load(additional,allow_pickle=False) as f:
            assert np.array_equal(f["grid_id"],grid.grid_id)
            values=np.concatenate([values,f["values"]],axis=1)
            shallow=np.concatenate([shallow,f["shallow"]],axis=1)
    weather={}
    for k,field in enumerate(FIELDS):
        a=values[:,:,k]
        valid=np.isfinite(a)
        ok=((~valid).astype(np.int16)@weights.astype(np.int16)==0)&supported
        mass=np.where(valid,a,0)
        total=field in {"precipitation_mm","radiation_mj"}
        if total:
            x=(mass/WIDTH[ii])@weights
            suffix="_sum"
        else:
            x=mass@weights/weights.sum(axis=0)
            suffix="_mean"
        weather[field+suffix]=np.where(ok,x,np.nan).astype(np.float32)
    valid=np.isfinite(shallow)
    ok=((~valid).astype(np.int16)@weights.astype(np.int16)==0)&supported
    weather["shallow_0_28cm_mean"]=np.where(ok,np.where(valid,shallow,0)@weights/weights.sum(axis=0),np.nan).astype(np.float32)
    return weather,((weights>0).sum(axis=0),np.any((weights>0)&(weights<WIDTH[ii,None]),axis=0))


def annual_attributes(y,g):
    fy=cvp_year(y)
    t=BASE/"forest_annual_attributes"/"terrain"/f"forest_map_year={fy}"/"terrain.parquet"
    f=pd.read_parquet(t,columns=["group_index",*TERRAIN]).set_index("group_index").reindex(g.group_index)
    for x in ("elevation","slope"):
        f.loc[f[x+"_valid_fraction"].lt(.5),x+"_mean"]=np.nan
    prior=y-1
    path=BASE/"forest_annual_attributes"/f"year={prior}"/"landcover.parquet"
    if path.exists():
        p=pd.read_parquet(path,columns=["group_index","period_end",*LANDCOVER])
        assert (day(p.period_end)<day(f"{y}-01-01")).all()
        p=p.drop(columns="period_end").set_index("group_index").reindex(g.group_index)
        for field in LANDCOVER[:-1]:
            p.loc[p.classified_valid_fraction.lt(.5),field]=np.nan
        f=f.join(p.add_prefix("prior_"),validate="one_to_one")
    else:
        for name in LANDCOVER:
            f["prior_"+name]=np.nan
    loss=BASE/"disturbance_history/kind=forest_loss"/f"year={prior}"/"loss.parquet"
    columns=["group_index","target_area_m2","valid_land_area_m2","annual_loss_fraction","period_end"]
    if loss.exists():
        d=pd.read_parquet(loss,columns=columns).set_index("group_index").reindex(g.group_index)
        assert (day(d.period_end.dropna())<day(f"{y}-01-01")).all()
        f["prior_loss_fraction"]=d.annual_loss_fraction.where(d.valid_land_area_m2>=.5*d.target_area_m2)
    else:
        f["prior_loss_fraction"]=np.nan
    fire=[]
    for month in range(6,10):
        path=BASE/"disturbance_history/kind=fire"/f"year={prior}"/f"{prior}-{month:02d}-01.parquet"
        d=pd.read_parquet(path,columns=["group_index","period_end","valid_observed_fraction","burned_fraction"])
        assert (day(d.period_end)<day(f"{y}-01-01")).all()
        d=d.set_index("group_index").reindex(g.group_index)
        fire.append(d.burned_fraction.where(d.valid_observed_fraction.ge(.5)))
    f["prior_jun_sep_fire_monthly_fraction_sum"]=pd.concat(fire,axis=1).sum(axis=1,min_count=4)
    return f.astype(np.float32)


def legal_target(f,metric):
    ok=f.eligible_at_map_year&~f.source_period_crosses_forest_map_switch
    ok&=f[f"{metric}_sufficient_valid_forest_area"].astype(bool)
    frac=f[f"{metric}_valid_area_fraction"].to_numpy()
    assert np.all(frac[ok]>=.5)
    if metric.endswith("evi"):
        prefix=metric
        lo=f[prefix+"_observation_doy_min"].to_numpy(float)
        hi=f[prefix+"_observation_doy_max"].to_numpy(float)
        zero=day(f["period_start"].iloc[0][:4]+"-01-01")-1
        lo=lo+zero;hi=hi+zero
        end=day(f.evi_analysis_period_end)
        if metric.startswith("joint"):
            end=np.minimum(end, day(f.gpp_period_end))
        ok&=(lo>=day(f.period_start))&(lo<=hi)&(hi<=end)
    return ok


def ecological_calendar(y,paths):
    meta=[]
    for i,p in enumerate(paths):
        f=pq.ParquetFile(p).read(columns=["period_start","evi_analysis_period_end","gpp_period_end"],
                                use_threads=False).slice(0,1).to_pylist()[0]
        start=int(day(f["period_start"]))
        assert start==int(day(f"{y}-01-01"))+8*i
        meta.append((start,int(day(f["evi_analysis_period_end"]))+1,int(day(f["gpp_period_end"]))+1))
    return np.asarray(meta,dtype="int64")


def read_eco(path,y,groups):
    f=pq.ParquetFile(path).read(columns=RAW,use_threads=False).to_pandas().sort_values("group_index")
    assert len(f)==len(groups) and np.array_equal(f.group_index,groups.group_index)
    assert np.array_equal(f.grid_id,groups.grid_id) and np.array_equal(f.forest_type,groups.forest_type)
    assert f.forest_map_year.eq(cvp_year(y)).all() and f.processing_calendar_complete.all()
    return f


def next_history_state(previous):
    span=8
    history={metric:np.full((span,47539),np.nan,np.float32) for metric in ("evi","gpp")}
    last={metric:np.full(47539,np.iinfo(np.int32).min,dtype=np.int32) for metric in history}
    if previous is not None and previous.exists():
        columns=["group_index","slot","individual_evi","individual_gpp","period_end_exclusive"]
        old=pd.read_parquet(previous,columns=columns)
        for metric in history:
            good=old[old["individual_"+metric].notna()]
            # The stack holds only exactly contiguous prior slots. Prior accepted
            # values earlier than these slots still update the age flag.
            for slot in range(38,46):
                rows=good[good.slot.eq(slot)]
                history[metric][slot-38,rows.group_index]=rows["individual_"+metric]
            most_recent=good.sort_values("slot").drop_duplicates("group_index",keep="last")
            last[metric][most_recent.group_index]=most_recent.period_end_exclusive
    return history,last


def one_year(y,grid,g,previous):
    path=V3/f"year={y}"/"panel.parquet"
    receipt=path.parent/"receipt.json"
    if path.exists() and receipt.exists():
        return
    raw_paths=ecology_files(y)
    spec=ecological_calendar(y,raw_paths)
    cache=read_year(y,grid)
    # Distinct valid supports, sharing only where the calendar definitions agree.
    evi_weather,evi_support=weather_for_periods(y,spec[:,0],spec[:,1],grid,cache)
    if np.array_equal(spec[:,1],spec[:,2]):
        gpp_weather,gpp_support=evi_weather,evi_support
    else:
        gpp_weather,gpp_support=weather_for_periods(y,spec[:,0],spec[:,2],grid,cache)
    index=pd.Index(grid.grid_id).get_indexer(g.grid_id)
    assert (index>=0).all()
    context=annual_attributes(y,g)
    past,last=next_history_state(previous)
    eligible_sources=[]
    slot_counts=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for start in range(0,46,3):
            jobs=raw_paths[start:start+3]
            for n,f in enumerate(pool.map(lambda p:read_eco(p,y,g),jobs),start=start):
                eligible=f.eligible_at_map_year.to_numpy(bool)
                stored=f.loc[eligible,RAW].copy()
                stored["year"]=y;stored["slot"]=n
                stored["period_start_day"]=spec[n,0]
                stored["period_end_exclusive"]=max(spec[n,1],spec[n,2])
                stored["evi_period_end_exclusive"]=spec[n,1]
                stored["gpp_period_end_exclusive"]=spec[n,2]
                for weather,support,label in [(evi_weather,evi_support,"evi"),(gpp_weather,gpp_support,"gpp")]:
                    for k,matrix in weather.items():
                        stored[label+"_"+k]=matrix[index[eligible],n]
                    stored[label+"_overlap_pentads"]=support[0][n]
                    stored[label+"_partial_pentad_overlap"]=support[1][n]
                for metric,value in OBS.items():
                    mask=legal_target(f,metric).to_numpy()
                    values=np.where(mask,f[value].to_numpy(float),np.nan).astype(np.float32)
                    name=metric if metric.startswith("joint") else "individual_"+metric
                    stored[name]=values[eligible]
                    stored[name+"_observed"]=np.isfinite(values[eligible])
                    if metric in past:
                        memory=past[metric]
                        for k in (1,2,4,8):
                            stored[f"history_{metric}_{k}slots"]=memory[-k,eligible]
                        age=spec[n,0]-last[metric][eligible].astype(np.int64)
                        stored[f"history_{metric}_days_since_last_available"]=np.where(
                            (age>=0)&(age<10000),age,np.nan).astype(np.float32)
                        accepted=np.isfinite(values)
                        last[metric][accepted]=spec[n,1 if metric=="evi" else 2]
                        memory[:-1]=memory[1:].copy()
                        memory[-1]=values
                for col in context:
                    stored[col]=context[col].to_numpy()[eligible]
                for col in ("region","block_2","block_4","space_reserved","development_fold"):
                    stored[col]=g[col].to_numpy()[eligible]
                slot_counts.append((y,n,len(stored),int(stored.individual_evi_observed.sum()),
                                    int(stored.individual_gpp_observed.sum()),int((stored.joint_evi_observed&stored.joint_gpp_observed).sum())))
                eligible_sources.append(stored)
    panel=pd.concat(eligible_sources,ignore_index=True)
    assert not panel.duplicated(["grid_id","forest_type","slot"]).any()
    parquet_atomic(panel,path)
    pd.DataFrame(slot_counts,columns=["year","slot","eligible","evi","gpp","joint"]).to_csv(
        path.parent/"cohort_counts.csv",index=False)
    save_json(receipt,{"status":"PASS","year":y,"rows":len(panel),"sha256":sha(path),
        "prior_contiguous_year":y-1 if previous else None,
        "overlap_approximation":"Total precipitation/radiation share proportional to pentad overlap. Other quantities hold the observed pentad mean over overlapping days. Missing contributing pentads propagate.",
        "target_definition":"EVI observation DOY within its actual period; GPP composite daily rate; fixed native QA."})
    print("V3_PANEL_YEAR",y,len(panel),slot_counts[-1],flush=True)


def panel():
    verify_frozen()
    grid=split_registry()
    g=groups(grid).sort_values("group_index").reset_index(drop=True)
    for y in OPENED:
        prev=V3/f"year={y-1}"/"panel.parquet" if y-1 in OPENED else None
        one_year(y,grid,g,prev)
    counts=pd.concat([pd.read_csv(V3/f"year={y}"/"cohort_counts.csv") for y in OPENED],ignore_index=True)
    counts.to_csv(V3/"cohort_counts.csv",index=False)
    save_json(ROOT/"runs/P2/V3_PANEL/receipt.json",{"status":"PASS","rows":int(counts.eligible.sum()),
        "per_metric_observed":{k:int(counts[k].sum()) for k in ("evi","gpp","joint")},
        "years":list(OPENED),"embargoed_targets_read":False,"provenance":provenance([Path(__file__)])})


def pair():
    assert (ROOT/"runs/P2/V3_PANEL/receipt.json").exists()
    rows=[]
    key=["grid_id","year","slot"]
    stay=["period_start_day","gpp_period_end_exclusive","evi_period_end_exclusive","region","block_2",
          "block_4","space_reserved","development_fold","forest_map_year","evi_rootzone_mean","gpp_rootzone_mean"]
    forest_fields=["individual_evi","individual_gpp","joint_evi","joint_gpp",
                   "evi_observation_doy_min","evi_observation_doy_max","evi_valid_area_fraction",
                   "gpp_valid_area_fraction","target_area_m2","elevation_mean","slope_mean",
                   "historical_stability_fraction","prior_loss_fraction","prior_jun_sep_fire_monthly_fraction_sum"]
    for year in OPENED:
        path=V4/f"year={year}"/"pairs.parquet"
        p=pd.read_parquet(V3/f"year={year}"/"panel.parquet",columns=key+stay+forest_fields+["forest_type"])
        a=p[p.forest_type.eq("natural")].drop(columns="forest_type")
        b=p[p.forest_type.eq("planted")][key+forest_fields]
        out=a.merge(b,on=key,suffixes=("_nf","_pf"),validate="one_to_one")
        for metric in ("individual_evi","individual_gpp","joint_evi","joint_gpp"):
            out[metric+"_pf_minus_nf"]=out[metric+"_pf"]-out[metric+"_nf"]
        rows.append((year,len(a),len(b),len(out),*[int(out[k].notna().sum()) for k in
                    ("individual_evi_pf_minus_nf","individual_gpp_pf_minus_nf","joint_evi_pf_minus_nf","joint_gpp_pf_minus_nf")]))
        if not path.exists():
            parquet_atomic(out,path)
        print("V4_PAIR_YEAR",rows[-1],flush=True)
    stats=pd.DataFrame(rows,columns=["year","eligible_natural","eligible_planted","both_eligible",
                                    "paired_evi","paired_gpp","paired_joint_evi","paired_joint_gpp"])
    stats.to_csv(V4/"cohort_counts.csv",index=False)
    save_json(ROOT/"runs/P2/V4_PAIR/receipt.json",{"status":"PASS","rows":int(stats.both_eligible.sum()),
        "years":list(OPENED),"embargoed_targets_read":False,"provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["panel","pair"])
    {"panel":panel,"pair":pair}[parser.parse_args().command]()
