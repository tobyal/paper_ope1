"""Continuous national contrasts on actual composites, with block-aware coverage and estimates."""
import argparse
from pathlib import Path


import numpy as np
import pandas as pd

from .common import CFG, DERIVED, OPENED, PRIOR, ROOT, day, parquet_atomic, provenance, save_json, split_registry
from .event_view import reference_fits
from .hydro import END, START, V1
from .panel import V3, V4, overlap_weights
from .sequence_data import PACK

DEST=DERIVED/"continuous_association_v1"
TABLES=ROOT/"tables"
STATE_NAMES=np.array(["outside accepted event","intensification","low","post-rewet up to 64d","mixed phase"])
RECEIPTS=ROOT/"runs"


def original_states(grids):
    event=pd.read_parquet(PRIOR/"runs/completion_r03/tables/hydro_events_fixed.parquet",
                          columns=["grid_id","onset_idx","dry_idx","stop_idx","status"])
    event=event[event.status.eq("accepted")].sort_values(["grid_id","onset_idx"])
    pos=grids.get_indexer(event.grid_id)
    assert (pos>=0).all()
    state=np.zeros((len(grids),len(START)),dtype=np.int8)
    # Post-rewet is filled first. A succeeding valid event takes precedence.
    rel=np.searchsorted(START,END[event.stop_idx.to_numpy()]+64,side="right")-1
    for i,onset,dry,stop,last in zip(pos,event.onset_idx,event.dry_idx,event.stop_idx,rel):
        state[i,stop+1:last+1]=3
    for i,onset,dry,stop in zip(pos,event.onset_idx,event.dry_idx,event.stop_idx):
        state[i,onset:dry]=1
        state[i,dry:stop]=2
        if stop < len(START): state[i,stop]=4
    return state


def mean_on_overlap(values,weights,length):
    finite=np.isfinite(values)
    obs=finite.astype(np.int16)@weights
    val=np.where(finite,values,0)@weights
    return np.divide(val,obs,out=np.full(obs.shape,np.nan,dtype=np.float32),where=(obs==length)&(obs>0))


def time_weather(cal,rank,state,metric):
    positions=np.flatnonzero((END>cal[0,0])&(START<cal[:,2 if metric=="gpp" else 1].max()))
    win=cal[:,2 if metric=="gpp" else 1]
    weights=overlap_weights(cal[:,0],win,START[positions],END[positions]).astype(np.int16)
    percent=rank[:,positions]
    low=np.maximum(20-percent,0)
    result={}
    result["root_pct"]=mean_on_overlap(percent,weights,win-cal[:,0])
    result["root_deficit_pp"]=mean_on_overlap(low,weights,win-cal[:,0])
    present=weights>0
    curr=np.zeros(result["root_pct"].shape,np.int8)
    for slot in range(46):
        chosen=positions[present[:,slot]]
        if chosen.size and weights[:,slot].sum()==win[slot]-cal[slot,0]:
            a=state[:,chosen]
            same=(a==a[:,[0]]).all(axis=1)
            curr[:,slot]=np.where(same,a[:,0],4)
        else:
            curr[:,slot]=4
    result["phase"]=curr
    return result


def exposure_history(x,calendar,values,year,metric,site,slot):
    # Rank is reconstructed as a legal prior composite using that past metric's
    # own distinct source end. A prior interval overlapping issue is masked.
    t=(year-2003)*46+slot
    for lag in (1,2,4,8):
        src=t-lag; safe=np.maximum(src,0)
        endcol=1 if metric=="evi" else 2
        safe_pairs=(src>=0)&(calendar[safe,endcol]<=calendar[t,0])
        x["root_pct_lag_"+str(lag)]=np.where(safe_pairs,values[safe,site],np.nan)
    return x


def moment_stats(f,using=("unit","forest_area"), y="anomaly"):
    a=f[f[y].notna()].copy()
    if a.empty:
        return {}
    output={}
    b=a.block_2.nunique()
    n=a.grid_id.nunique()
    for wcol in using:
        w=np.ones(len(a)) if wcol=="unit" else a[wcol].to_numpy()/1e6
        if not np.any(w>0):
            continue
        z=a[y].to_numpy(dtype=np.float64)
        mean=float(np.average(z,weights=w))
        cluster=pd.Series(w*(z-mean)).groupby(a.block_2.to_numpy()).sum().to_numpy()
        d=np.sqrt(np.sum(cluster**2)*b/(b-1))/w.sum() if b>1 else np.nan
        output[wcol]={"n":len(z),"grids":n,"blocks":b,"mean":mean,"cluster_se":d,
                      "lower_95":mean-1.96*d,"upper_95":mean+1.96*d,
                      "supported":n>=100 and b>=10}
    return output


def summary_for(f,year,metric,estimate):
    records=[]
    for scope,cols in (("national_phase",["phase"]),("regional_phase",["region","phase"]),
                       ("national_exposure",["quintile"]),("national_all",[])):
        groups=f.groupby(cols,observed=True,sort=False) if cols else [((),f)]
        for key,g in groups:
            key=key if isinstance(key,tuple) else (key,)
            labels=dict(zip(cols,key))
            for unit in ["raw","anomaly","standardized"]:
                for weight,stat in moment_stats(g,y=unit).items():
                    records.append({"year":year,"metric":metric,"estimand":estimate,"scale":unit,
                                    "scope":scope,"weight":weight,**labels,**stat})
    return records


def legal_baseline(d,base,scale,s,g,component,raw):
    v=d[raw].to_numpy(dtype=np.float32)
    d["raw"]=v
    for key,arr in base.items():
        d["anomaly_"+key]=v-arr[s,g,component]
    d["anomaly"]=d.anomaly_median
    d["standardized"]=d.anomaly_median/scale[s,g,component]
    return d


def one_year(year,grid_index,cal,eco,lookup,quintiles):
    f=pd.read_parquet(V3/f"year={year}"/"panel.parquet",columns=[
        "grid_id","forest_type","slot","region","block_2","space_reserved","development_fold","target_area_m2",
        "individual_evi","individual_gpp","joint_evi","joint_gpp",
        "evi_temperature_c_mean","gpp_temperature_c_mean","evi_vpd_kpa_mean","gpp_vpd_kpa_mean",
        "evi_precipitation_mm_sum","gpp_precipitation_mm_sum",
        "history_evi_1slots","history_gpp_1slots","history_evi_2slots","history_gpp_2slots",
        "history_evi_4slots","history_gpp_4slots","history_evi_8slots","history_gpp_8slots",
        "history_evi_days_since_last_available","history_gpp_days_since_last_available",
    ])
    paired=pd.read_parquet(V4/f"year={year}"/"pairs.parquet",columns=[
        "grid_id","slot","region","block_2","space_reserved","development_fold","target_area_m2_nf","target_area_m2_pf",
        "individual_evi_nf","individual_evi_pf","individual_gpp_nf","individual_gpp_pf","joint_evi_nf","joint_evi_pf",
        "joint_gpp_nf","joint_gpp_pf",
    ])
    base,scale,years=reference_fits(eco,year,cal)
    common=["grid_id","slot","region","block_2","space_reserved","development_fold"]
    summary=[]; coverage=[]; pairs_w=[]; indiv=[]
    for metric in ("evi","gpp"):
        climate=lookup[metric]["annual"][year]
        for is_pair,sub,forest,cohort in [
            (False,f[f.forest_type.eq("natural")],"natural","individual"),
            (False,f[f.forest_type.eq("planted")],"planted","individual"),
            (True,paired,"pair","individual"),(True,paired,"pair","joint")]:
            g=grid_index.get_indexer(sub.grid_id);s=sub.slot.to_numpy(int)
            assert (g>=0).all()
            target=f"{cohort}_{metric}"
            component=int(metric=="gpp")
            d=sub[common].copy()
            d["year"]=year
            d["forest"]=forest
            d["cohort"]=cohort
            d["metric"]=metric
            d["phase"]=climate["phase"][g,s]
            d["root_pct"]=climate["root_pct"][g,s]
            d["root_deficit_pp"]=climate["root_deficit_pp"][g,s]
            d["quintile"]=np.where(d.root_pct.notna(),np.searchsorted(quintiles[metric],d.root_pct),-1)
            cols=[f"{metric}_temperature_c_mean",f"{metric}_vpd_kpa_mean",f"{metric}_precipitation_mm_sum"]
            if is_pair:
                climate_at_key=f.drop_duplicates(["grid_id","slot"]).set_index(["grid_id","slot"])[cols]
                weather_here=sub[["grid_id","slot"]].join(climate_at_key,on=["grid_id","slot"],validate="one_to_one")
            else:
                weather_here=sub
            d[["weather_temp","weather_vpd","weather_precip"]]=weather_here[cols].to_numpy()
            exposure_history(d,cal,lookup[metric]["all"],year,metric,g,s)
            if is_pair:
                d["forest_area"]=sub[["target_area_m2_nf","target_area_m2_pf"]].min(axis=1)
                pf=sub[target+"_pf"].to_numpy();nf=sub[target+"_nf"].to_numpy()
                d["raw"]=pf-nf
                for name,b in base.items():
                    d["anomaly_"+name]=(pf-b[s,g,component+2])-(nf-b[s,g,component])
                d["anomaly"]=d.anomaly_median
                d["standardized"]=(pf-base["median"][s,g,component+2])/scale[s,g,component+2]-(nf-base["median"][s,g,component])/scale[s,g,component]
                pairs_w.append(d)
            else:
                d["forest_area"]=sub.target_area_m2.to_numpy()
                actual=sub[target].to_numpy()
                nf_or_pf=component+2*int(forest=="planted")
                d[target]=actual
                legal_baseline(d,base,scale,s,g,nf_or_pf,target)
                d["history_last_age_days"]=sub[f"history_{metric}_days_since_last_available"].to_numpy()
                for lag in (1,2,4,8):
                    d[f"target_history_{lag}"]=sub[f"history_{metric}_{lag}slots"].to_numpy()
                indiv.append(d)
            key=["region","phase"]
            flags=d[key].copy()
            flags["all"]=1
            for column in ("raw","anomaly_median","anomaly_mean","anomaly_harmonic","standardized",
                           "root_pct","root_pct_lag_1","root_pct_lag_2","root_pct_lag_4","root_pct_lag_8",
                           *([] if is_pair else ["target_history_1","target_history_2","target_history_4","target_history_8"])):
                flags[column]=d[column].notna().astype("int8")
                if column.startswith(("root_pct","target_history")):
                    flags[column+"_plus_target"]=(d[column].notna()&d.raw.notna()).astype("int8")
            counts=flags.groupby(key,observed=True).sum().reset_index()
            counts=counts.assign(year=year,forest=forest,cohort=cohort,metric=metric,
                                 reference_years=",".join(map(str,years)))
            coverage.append(counts)
            label=forest+"_"+cohort
            summary.extend(summary_for(d,year,metric,label))
    return pd.concat(indiv,ignore_index=True),pd.concat(pairs_w,ignore_index=True),pd.DataFrame(summary),pd.concat(coverage,ignore_index=True)


def panel():
    assert (PACK/"receipt.json").exists()
    assert (ROOT/"runs/P2/V4_PAIR/receipt.json").exists()
    DEST.mkdir(parents=True,exist_ok=True);TABLES.mkdir(exist_ok=True)
    grid=split_registry()
    grid_index=pd.Index(grid.grid_id)
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    eco=np.load(PACK/"ecology.npy",mmap_mode="r")

    r=CFG["water"]["reference_fixed"]
    rank=np.load(V1/"ranks"/f"rootzone_{r[0]}_{r[1]}.npy",mmap_mode="r").reshape(len(grid),-1)
    state=original_states(grid_index)
    look={k:{"annual":{},"all":np.full((len(cal),len(grid)),np.nan,np.float32)} for k in ("evi","gpp")}
    for year in range(2003,2021):
        i=cal[:,3]==year


        for metric,looked in look.items():
            w=time_weather(cal[i],rank,state,metric)
            looked["annual"][year]=w
            looked["all"][i]=w["root_pct"].T

    training=np.isin(cal[:,3],range(2003,2011))
    discovery=(~grid.space_reserved).to_numpy()
    quintiles={metric:np.nanquantile(x["all"][training][:,discovery],[.2,.4,.6,.8]).tolist()
               for metric,x in look.items()}
    save_json(DEST/"exposure_bins.json",{"percentile_quintiles":quintiles,"fit_years":[2003,2010],
        "space_reserved_excluded":True})
    estimates=[]; covers=[]
    for year in OPENED:
        folder=DEST/f"year={year}"
        summary=folder/"effects.csv"
        coverage=folder/"coverage.csv"
        if not (folder/"receipt.json").exists():
            a,b,out,c=one_year(year,grid_index,cal,eco,look,quintiles)
            parquet_atomic(a,folder/"individual.parquet");parquet_atomic(b,folder/"pair.parquet")
            out.to_csv(summary,index=False)
            c.to_csv(coverage,index=False)
            save_json(folder/"receipt.json",{"status":"PASS","individual":len(a),"pair":len(b)})
        out=pd.read_csv(summary);c=pd.read_csv(coverage)
        estimates.append(out);covers.append(c)
        print("R2_CONTINUOUS_PANEL",year,len(out),len(c),flush=True)
    estimate=pd.concat(estimates,ignore_index=True)
    cover=pd.concat(covers,ignore_index=True)
    labels=dict(enumerate(STATE_NAMES))
    estimate["phase_label"]=estimate.phase.map(labels)
    cover["phase_label"]=cover.phase.map(labels)
    estimate.to_csv(TABLES/"continuous_ecological_response.csv",index=False)
    cover.to_csv(TABLES/"ecological_support_comparison.csv",index=False)
    artifacts=["tables/continuous_ecological_response.csv","tables/ecological_support_comparison.csv"]
    meta={"status":"PASS","rows":int(cover.raw.sum()),"eligible_metric_rows":int(cover["all"].sum()),
          "anomaly_fit":"2003–2014 except current evaluated year; scientific retrospective, not forecast",
          "source_drought_phase":"Round 1 fixed accepted ledger; composite must remain within entire phase; mixed retained separately",
          "physical_units":["EVI","kg C m-2 day-1"],"artifacts":artifacts,"embargoed_targets_read":False,
          "provenance":provenance([Path(__file__)])}
    for name in ("full_individual_panel","paired_panel","history_1_2_4_8"):
        save_json(RECEIPTS/"B04"/name/"receipt.json",meta|{"comparison":name})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["panel"])
    panel()

