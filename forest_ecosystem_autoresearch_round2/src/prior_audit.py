"""Independent raw-table spot recomputation on already-open Round 1 cases."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .common import (BASE, META, PRIOR, ROOT, day, ecology_files, groups, provenance, save_json,
                     split_registry, verify_frozen)

DISC=PRIOR/"runs/discovery/tables"
YEARS=tuple(range(2003,2015))


def cases():
    columns=["hydro_event_id","grid_id","region","metric","forest_type","year","dry_support_status",
             "pre_window_start","pre_window_end_exclusive","dry_window_start","dry_window_end_exclusive",
             "pre_valid_slot_bits","dry_valid_slot_bits","pre_anomaly","dry_anomaly",
             "pre_paired_periods","dry_paired_periods"]
    files=[DISC/"ecological_response_events/variant=median"/f"year={y}.parquet" for y in (2005,2009,2014)]
    f=pd.concat([pd.read_parquet(p,columns=columns) for p in files],ignore_index=True)
    a=f[f.forest_type.eq("natural")].copy()
    a["sampling_key"]=pd.util.hash_pandas_object(a[["hydro_event_id","metric"]],index=False)
    a=a.sort_values("sampling_key")
    choices=[];used=set()
    def take(sample,n):
        for r in sample.itertuples():
            if r.hydro_event_id in used:continue
            used.add(r.hydro_event_id);choices.append((r.hydro_event_id,r.metric));n-=1
            if not n:break
    for _,sub in a.groupby("region",sort=True):
        take(sub[sub.dry_support_status.eq("analyzable")],1)
    for status in sorted(a.dry_support_status.unique()):
        if status!="analyzable":take(a[a.dry_support_status.eq(status)],2)
    for metric in ("evi","gpp"):
        take(a[a.metric.eq(metric)&a.dry_support_status.eq("analyzable")],6)
    if len(choices)<24:
        take(a,24-len(choices))
    keys=pd.DataFrame(choices,columns=["hydro_event_id","metric"])
    ret=f.merge(keys,on=["hydro_event_id","metric"],validate="many_to_one")
    assert len(keys)>=24 and ret.hydro_event_id.nunique()==len(keys)
    assert set(ret.metric)=={"evi","gpp"} and ret.region.nunique()>=5
    return ret


def frozen_water(ledger,registry):
    start=np.concatenate([day(f"{y}-01-01")+5*np.arange(73) for y in range(1981,2021)])
    old=registry.set_index("grid_id")
    tasks=defaultdict(set)
    required=set(range(1981,2003))
    for r in ledger.itertuples():
        required.update(1981+np.arange(r.onset_idx,r.stop_idx+1)//73)
    for gid in ledger.grid_id.unique():
        g=old.loc[gid]
        coords=f"r{g.grid_row//64:02d}_c{g.grid_col//64:02d}.parquet"
        for year in required:
            tasks[(int(year),coords)].add(gid)
    def load(item):
        (year,name),keys=item
        path=BASE/"hydrology_pentad"/f"year={year}"/name
        f=pq.ParquetFile(path).read(columns=["grid_id","pentad","period_start",
            "rootzone_soil_moisture_mean","rootzone_soil_moisture_valid_days","period_days"],use_threads=False).to_pandas()
        f=f[f.grid_id.isin(keys)].copy()
        assert len(f)==len(keys)*73 and not f.duplicated(["grid_id","pentad"]).any()
        assert np.array_equal(day(f.period_start),start[(year-1981)*73+f.pentad.to_numpy()-1])
        f["year"]=year
        return f
    with ThreadPoolExecutor(max_workers=4) as pool:
        raw=pd.concat(pool.map(load,tasks.items()),ignore_index=True).set_index(["grid_id","year","pentad"])
    assert raw.index.is_unique
    proof=[]
    for r in ledger.itertuples():
        grid=raw.loc[r.grid_id]
        values=[]
        for t in range(r.onset_idx,r.stop_idx+1):
            yy=1981+t//73;ss=t%73+1
            target=grid.loc[(yy,ss),"rootzone_soil_moisture_mean"]
            ref=np.array([grid.loc[(y,ss),"rootzone_soil_moisture_mean"] for y in range(1981,2003)])
            ref=ref[np.isfinite(ref)]
            assert len(ref)>=19 and np.isfinite(target)
            val=100*(np.count_nonzero(ref<target)+.5*np.count_nonzero(ref==target))/len(ref)
            values.append(float(np.float32(val)))
        q=np.asarray(values)
        cross=r.dry_idx-r.onset_idx
        assert q[0]>40 and np.all((q[1:cross]>20)&(q[1:cross]<=40))
        assert np.all(q[cross:-1]<=20) and q[-1]>20
        low=q[cross:-1]
        inc=np.flatnonzero(np.diff(low)>0)
        m=int(inc[0]) if len(inc) else len(low)-1
        while m>0 and low[m-1]==low[m]:m-=1
        minimum=cross+m+r.onset_idx
        speed=(40-low[m])/(minimum-r.onset_idx)
        assert minimum==r.minimum_idx
        assert np.isclose(low[m],r.first_minimum_percentile,rtol=0,atol=1e-6)
        assert np.isclose(speed,r.speed_pp_per_pentad,rtol=0,atol=1e-6)
        assert ("FD" if speed>=5 else "SD")==r.drought_type
        proof.append({"hydro_event_id":r.hydro_event_id,"minimum_percentile":low[m],"speed_pp_pentad":speed,
                      "onset_index":r.onset_idx,"dry_cross_index":r.dry_idx,"verified_recovery_index":r.stop_idx,
                      "raw_reference_years":22,"independent_event_check":"PASS"})
    return pd.DataFrame(proof)


def match_year_block(panel,registry):
    targets=defaultdict(set)
    grid_groups=registry.groupby("grid_id").group_index.apply(lambda x:tuple(x))
    cols=["group_index","forest_type","period_start","gpp_period_end","gpp_period_days",
          "evi_analysis_period_end","evi_observation_doy_min","evi_observation_doy_max",
          "eligible_at_map_year","source_period_crosses_forest_map_switch",
          "evi_sufficient_valid_forest_area","gpp_sufficient_valid_forest_area",
          "evi_weighted_mean","gpp_daily_mean","evi_weight_sum","evi_weighted_sum",
          "gpp_weight_sum","gpp_weighted_sum","target_area_m2","evi_valid_area_fraction","gpp_valid_area_fraction"]
    keys=panel.groupby(["hydro_event_id","metric"],sort=False)
    slots={}
    for (eid,metric),f in keys:
        row=f.iloc[0];year=int(row.year)
        per=[]
        for label in ("pre","dry"):
            left=day(row[label+"_window_start"]);right=day(row[label+"_window_end_exclusive"])
            a=day(f"{year}-01-01")+8*np.arange(46)
            chosen=np.flatnonzero((a>=left)&(a<right)).tolist()
            slots[(eid,metric,label)]=chosen
            per.extend(chosen)
        subset=grid_groups[row.grid_id]
        for y in YEARS:
            for slot in set(per):
                targets[(y,slot)].update(subset)
    def load(task):
        (y,s),rows=task
        p=ecology_files(y)[s]
        f=pq.ParquetFile(p).read(columns=cols,use_threads=False).to_pandas()
        out=f[f.group_index.isin(rows)].copy()
        assert len(out)==len(rows)
        out["year"]=y;out["slot"]=s
        return out
    with ThreadPoolExecutor(max_workers=4) as pool:
        obs=pd.concat(pool.map(load,targets.items()),ignore_index=True).set_index(["year","slot","group_index"])
    assert obs.index.is_unique
    rows=[]
    for (eid,metric),d in keys:
        r=d.iloc[0];year=int(r.year)
        gid=r.grid_id
        ii=registry[registry.grid_id.eq(gid)].set_index("forest_type").group_index.to_dict()
        raw_col="gpp_daily_mean" if metric=="gpp" else "evi_weighted_mean"
        by_type=d.set_index("forest_type")
        for phase in ("pre","dry"):
            start=day(r[phase+"_window_start"]);stop=day(r[phase+"_window_end_exclusive"])
            found=[]
            for s in slots[(eid,metric,phase)]:
                if set(ii)!={"natural","planted"}:
                    continue
                ordered=[ii["natural"],ii["planted"]]
                current=obs.loc[[(year,s,i) for i in ordered]]
                if metric=="gpp":
                    ends=day(current.gpp_period_end)
                    divides=current.gpp_period_days.to_numpy()
                else:
                    ends=day(current.evi_analysis_period_end)
                    divides=np.ones(2)
                    base=day(f"{year}-01-01")-1
                    if not np.all((current.evi_observation_doy_min+base>=start)&
                                  (current.evi_observation_doy_max+base<stop)&
                                  (current.evi_observation_doy_min<=current.evi_observation_doy_max)):
                        continue
                mask=current.eligible_at_map_year&~current.source_period_crosses_forest_map_switch
                mask&=current[metric+"_sufficient_valid_forest_area"]
                if not (ends<stop).all() or not mask.all():
                    continue
                ref=[]
                for y in YEARS:
                    if y==year:continue
                    b=obs.loc[[(y,s,i) for i in ordered]]
                    good=b.eligible_at_map_year&~b.source_period_crosses_forest_map_switch
                    good&=b[metric+"_sufficient_valid_forest_area"]
                    if metric=="evi":
                        offset=day(f"{y}-01-01")-1
                        good&=(b.evi_observation_doy_min+offset>=day(b.period_start))&(
                            b.evi_observation_doy_max+offset<=day(b.evi_analysis_period_end))&(
                            b.evi_observation_doy_min<=b.evi_observation_doy_max)
                    a=b[raw_col].to_numpy(dtype=np.float32)
                    if good.all() and np.isfinite(a).all():ref.append(a)
                if len(ref)<4:continue
                # Independent division of native area-weighted sufficient statistics.
                weight=current[metric+"_weight_sum"].to_numpy(float)
                mean=current[metric+"_weighted_sum"].to_numpy(float)/weight/divides
                assert np.allclose(mean,current[raw_col],rtol=1e-7,atol=1e-9)
                assert np.allclose(weight/current.target_area_m2,current[metric+"_valid_area_fraction"],
                                   rtol=1e-7,atol=1e-8)
                found.append((s,mean.astype(np.float32)-np.median(np.stack(ref),axis=0),len(ref)))
            bits=sum(1<<x[0] for x in found)
            expected=int(by_type.loc["natural",phase+"_valid_slot_bits"])
            assert bits==expected,(eid,metric,phase,bits,expected)
            assert int(by_type.loc["planted",phase+"_valid_slot_bits"])==bits
            recomputed=np.array([x[1] for x in found]).mean(axis=0) if len(found)>=2 else [np.nan]*2
            actual=by_type.loc[["natural","planted"],phase+"_anomaly"].to_numpy(float)
            assert np.allclose(actual,recomputed,rtol=0,atol=1e-7,equal_nan=True),(eid,metric,phase,actual,recomputed)
            for typ,target,value in zip(["natural","planted"],actual,recomputed):
                rows.append({"hydro_event_id":eid,"metric":metric,"forest_type":typ,"phase":phase,
                             "year":year,"region":r.region,"audited_matched_composites":len(found),
                             "matched_bitmask":bits,"native_recomputation":value,"prior_value":target,
                             "dry_support_status":r.dry_support_status})
    return pd.DataFrame(rows)


def main():
    verify_frozen()
    p=cases()
    grid=split_registry()
    proof=ROOT/"runs/P0/independent_20_source_recomputations"
    proof.mkdir(parents=True,exist_ok=True)
    h=pd.read_parquet(DISC/"hydro_events.parquet",columns=["hydro_event_id","grid_id","drought_type",
       "onset_idx","dry_idx","minimum_idx","stop_idx","first_minimum_percentile","speed_pp_per_pentad"])
    selected=h[h.hydro_event_id.isin(p.hydro_event_id)]
    assert len(selected)==p.hydro_event_id.nunique()
    water=frozen_water(selected,grid)
    water.to_csv(proof/"hydrological_source_spot_check.csv",index=False)
    eco=match_year_block(p,groups(grid))
    eco.to_csv(proof/"ecological_source_spot_check.csv",index=False)
    save_json(proof/"receipt.json",{"status":"PASS","rows":len(selected),"phase_metric_forest_checks":len(eco),
      "regions":sorted(p.region.unique()),"support_cases":sorted(p.dry_support_status.unique()),
      "used_years":list(YEARS),"source_ecology_embargo_respected":True,"provenance":provenance([Path(__file__)])})
    print("P0_SOURCE_RECOMPUTATIONS",len(selected),len(eco),flush=True)


if __name__=="__main__":
    main()
