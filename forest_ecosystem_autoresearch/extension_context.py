"""Common event features from frozen climate, terrain and strictly prior disturbance."""
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from common import BASE, META, ROOT, days, grids, json_atomic, parquet_atomic, require_frozen, sha
from completion_hydro import RUN as CLOSE, R02
from confirmation_hydro import START, END
from hydro import cvp_year

RUN=ROOT/"runs"/"extension_r04"
DISC=ROOT/"runs/discovery/tables"
ARMS=("temporal","space_calibrated","joint_calibrated")


def registration():
    require_frozen()
    RUN.mkdir(parents=True,exist_ok=True)
    hashes={"protocol_sha256":sha(ROOT/"extension_protocol.json"),
            "confirmation_sha256":sha(R02/"complete.json"),
            "source_sha256":sha(META/"dataset_version.json"),
            "hydro_sha256":sha(CLOSE/"hydro_complete.json")}
    p=RUN/"registration.json"
    if p.exists():
        assert json.loads(p.read_text())["hashes"]==hashes
    else:
        json_atomic(p,{"utc":dt.datetime.now(dt.timezone.utc).isoformat(),"hashes":hashes,
                     "confirmation_previously_opened":True,"scope":"exploratory_transfer"})


def targets():
    discovered=[]
    fields=["hydro_event_id","forest_type","metric","year","pre_anomaly","dry_anomaly"]
    for p in sorted((DISC/"ecological_response_events/variant=median").glob("*.parquet")):
        f=pd.read_parquet(p,columns=fields,filters=[("metric","=","gpp")])
        f["phase_change"]=1000*(f.dry_anomaly-f.pre_anomaly)
        w=f.pivot(index=["hydro_event_id","year"],columns="forest_type",values="phase_change")
        w["effect"]=w.planted-w.natural
        observed=w[["effect"]].dropna().reset_index()
        observed["arm"]="discovery"
        discovered.append(observed)
    for arm in ARMS:
        files=sorted((R02/"tables/events"/arm/"median").glob("*.parquet"))
        assert len(files)==(12 if arm=="space_calibrated" else 4)
        for path in files:
            f=pd.read_parquet(path,columns=["hydro_event_id","year","effect"]).dropna()
            f["arm"]=arm
            discovered.append(f)
    target=pd.concat(discovered,ignore_index=True)
    assert not target.duplicated(["hydro_event_id","arm"]).any()
    return target


def event_features(target,grid):
    fields=["hydro_event_id","grid_id","block_2","region","year","status","drought_type",
            "onset_idx","dry_idx","stop_idx","first_minimum_percentile","speed_pp_per_pentad",
            "below20_deficit_percentile_days","dry_pentads","duration_days"]
    h=pd.read_parquet(CLOSE/"tables/hydro_events_fixed.parquet",columns=fields)
    accepted=h[h.status.eq("accepted")].drop(columns="status").sort_values(["grid_id","onset_idx"])
    prev=accepted.groupby("grid_id").stop_idx.shift()
    day=START[accepted.onset_idx.to_numpy()]
    prev_day=START[np.minimum(prev.fillna(0).to_numpy(int),len(START)-1)]
    accepted["days_since_previous_recovery_capped"]=np.minimum(365,np.maximum(0,day-prev_day))
    f=target.merge(accepted,on=["hydro_event_id","year"],validate="one_to_one")
    assert len(f)==len(target)
    f=f.merge(grid[["grid_id","latitude","longitude","block_4","space_reserved"]],on="grid_id",validate="many_to_one")
    assert f.space_reserved.eq(f.arm.isin(["space_calibrated","joint_calibrated"])).all()
    f["pre_a"]=START[f.onset_idx]-24
    f["pre_b"]=START[f.onset_idx]
    f["dry_a"]=START[f.dry_idx]
    f["dry_b"]=np.minimum(f.dry_a+32,START[f.stop_idx])
    target_doy=f.dry_a.to_numpy()-days(f.year.astype(str)+"-01-01")
    f["season_sin"]=np.sin(2*np.pi*target_doy/365.25)
    f["season_cos"]=np.cos(2*np.pi*target_doy/365.25)
    index=pd.Index(grid.grid_id)
    o=np.stack([np.load(R02/"climate_cache"/f"{y}.npy",allow_pickle=False)
                for y in range(1981,2003)],axis=1)
    n=np.isfinite(o).sum(axis=(1,2))
    mean=np.divide(np.nansum(o,axis=(1,2)),n,out=np.full(len(grid),np.nan),where=n>=.85*22*73)
    f["historical_soil_m3_m3"]=mean[index.get_indexer(f.grid_id)]
    del o
    return f


def climate_for_year(f,grid,year):
    columns=["grid_id","pentad","period_start","period_end","period_days","calendar_complete",
             "temperature_c_mean","vpd_kpa_mean","precipitation_mm_sum"]
    paths=sorted((BASE/"hydrology_pentad"/f"year={year}").glob("*.parquet"))
    assert len(paths)==34
    raw=pd.concat([pq.ParquetFile(p).read(columns=columns,use_threads=False).to_pandas() for p in paths])
    assert len(raw)==len(grid)*73 and not raw.duplicated(["grid_id","pentad"]).any()
    row=pd.Index(grid.grid_id).get_indexer(raw.grid_id)
    k=raw.pentad.to_numpy()-1
    ix=(year-1981)*73+k
    assert (row>=0).all() and ((k>=0)&(k<73)).all()
    assert np.array_equal(days(raw.period_start),START[ix]) and np.array_equal(days(raw.period_end),END[ix])
    assert raw.calendar_complete.all()
    original=np.full((len(grid),73,3),np.nan)
    original[row,k]=raw[columns[-3:]].to_numpy()
    episode=original[pd.Index(grid.grid_id).get_indexer(f.grid_id)]
    loc=np.arange((year-1981)*73,(year-1981+1)*73)
    width=END[loc]-START[loc]+1
    labels=["temperature_c","vpd_kpa","precipitation_mm_day"]
    out=f.copy()
    for phase in ("dry","pre"):
        kept=(START[loc]>=f[phase+"_a"].to_numpy()[:,None])&(END[loc]<f[phase+"_b"].to_numpy()[:,None])
        weights=(kept*width)
        total=weights.sum(axis=1)
        out[phase+"_weather_days"]=total
        for i,name in enumerate(labels):
            x=episode[:,:,i]
            if i==2:x=x/width
            complete=(np.isfinite(x)|~kept).all(axis=1)&(total>0)
            out[phase+"_"+name]=np.divide(np.where(kept,x,0).dot(width),total,
                    out=np.full(len(f),np.nan),where=complete)
    print("R04_CLIMATE_YEAR",year,len(f),flush=True)
    return out


def paired_input(path, cols, valid, value_names):
    f=pd.read_parquet(path,columns=list(dict.fromkeys(["grid_id","forest_type",*cols])))
    assert not f.duplicated(["grid_id","forest_type"]).any()
    f.loc[~valid(f),value_names]=np.nan
    w=f.pivot(index="grid_id",columns="forest_type",values=value_names)
    out=pd.DataFrame(index=w.index)
    for c in value_names:
        out[c+"_pf_minus_nf"]=w[c].planted-w[c].natural
        out[c+"_mean"]=.5*(w[c].planted+w[c].natural)
    return out.reset_index()


def context(f):
    bymap=[]
    for fy in sorted({cvp_year(y) for y in f.year.unique()}):
        path=BASE/"forest_annual_attributes/terrain"/f"forest_map_year={fy}"/"terrain.parquet"
        x=paired_input(path,["eligible_at_map_year","elevation_valid_fraction","slope_valid_fraction",
                              "elevation_mean","slope_mean","target_area_m2"],
            lambda z:z.eligible_at_map_year&z.elevation_valid_fraction.ge(.5)&z.slope_valid_fraction.ge(.5),
            ["elevation_mean","slope_mean","target_area_m2"])
        x["forest_map_year"]=fy;bymap.append(x)
    f["forest_map_year"]=f.year.map(cvp_year)
    result=f.merge(pd.concat(bymap),on=["grid_id","forest_map_year"],validate="many_to_one")
    assert len(result)==len(f)
    result["forest_area_delta_million_m2"]=result.target_area_m2_pf_minus_nf/1e6
    history=[]
    for year in sorted(f.year.unique()):
        prior=year-1
        h=paired_input(BASE/"disturbance_history"/"kind=forest_loss"/f"year={prior}"/"loss.parquet",
            ["eligible_at_map_year","valid_land_area_m2","target_area_m2","annual_loss_fraction"],
            lambda t:t.eligible_at_map_year&t.valid_land_area_m2.ge(.5*t.target_area_m2),
            ["annual_loss_fraction"])
        monthly=[]
        for month in range(6,10):
            p=BASE/"disturbance_history"/"kind=fire"/f"year={prior}"/f"{prior}-{month:02d}-01.parquet"
            assert p.exists(),p
            m=paired_input(p,["eligible_at_map_year","valid_observed_fraction","burned_fraction"],
              lambda t:t.eligible_at_map_year&t.valid_observed_fraction.ge(.5),["burned_fraction"])
            monthly.append(m.set_index("grid_id"))
        obs=pd.concat(monthly,axis=0)
        # This is the sum of four monthly fractions, not a unique burned area.
        fire=obs.groupby(level=0).sum(min_count=4).rename(columns=lambda c:"jun_sep_burn_sum_"+c)
        h=h.merge(fire,on="grid_id",validate="one_to_one")
        h["year"]=year
        history.append(h)
    out=result.merge(pd.concat(history),on=["grid_id","year"],validate="many_to_one")
    assert len(out)==len(result)
    return out


def main():
    registration()
    grid=grids("all")
    f=event_features(targets(),grid)
    with ThreadPoolExecutor(max_workers=3) as pool:
        weather=pd.concat(list(pool.map(lambda item:climate_for_year(item[1],grid,item[0]),
                           list(f.groupby("year",sort=True)))),ignore_index=True)
    out=context(weather)
    assert len(out)==len(f) and not out.duplicated(["hydro_event_id","arm"]).any()
    parquet_atomic(out,RUN/"tables/model_features.parquet")
    json_atomic(RUN/"features_complete.json",{"status":"PASS","rows":len(out),
        "counts":out.arm.value_counts().to_dict(),"feature_code_sha256":sha(ROOT/"extension_context.py")})
    print("R04_FEATURES_COMPLETE",out.arm.value_counts().to_dict(),flush=True)


if __name__=="__main__":
    main()
