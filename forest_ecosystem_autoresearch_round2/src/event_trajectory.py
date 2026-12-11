"""Align observed ecological composites to three hydrological anchor clocks."""
from pathlib import Path

import numpy as np
import pandas as pd

from .common import OPENED, ROOT, cvp_year, parquet_atomic, provenance, save_json
from .event_view import load_events, reference_fits
from .hydro import END, START
from .sequence_data import PACK

DEST=ROOT/"runs/B02/three_anchor_trajectories"
ANCHORS=("onset","first_low","rewetting")
RANGE=np.arange(-8,8)


def summarize(data,key,how):
    values=[]
    for typ,group in data.groupby(["event_type","metric","anchor","bin"],observed=True,sort=False):
        ranks={k:v for k,v in zip(["event_type","metric","anchor","bin"],typ)}
        g=group[group[key].notna()]
        if g.empty:
            continue
        value=g[key].to_numpy()
        mean=value.mean()
        q=pd.Series(value-mean).groupby(g.block_2.to_numpy()).sum().to_numpy()
        n=len(q)
        se=np.sqrt((q*q).sum()*n/(n-1))/len(value) if n>1 else np.nan
        values.append({**ranks,"cohort":how,"endpoint":key,"n":len(g),
                        "n_event":g.event_id.nunique(),"n_grid":g.grid_id.nunique(),"n_block":n,
                        "mean":mean,"lower":mean-1.96*se,"upper":mean+1.96*se,
                        "full_support_days_mean":g.duration.mean(),
                        "offset_min":g.relative_start.min(),"offset_max_end":g.relative_end.max()})
    return values


def window_events(rows,positions,site,cal,y,bases,year):
    m=rows["anchor_day"].to_numpy()
    offsets=cal[positions,0][None,:]-m[:,None]
    bins=np.floor_divide(offsets,8)
    keep=(bins>=-8)&(bins<=7)
    events,time=np.nonzero(keep)
    gg=site[events]
    slots=positions[time]
    if not len(gg):
        return []
    chunk=rows.iloc[events]
    t=slots%46
    dates=cal[slots,3]
    same_identity=np.asarray([cvp_year(int(x))==cvp_year(year) for x in dates]); raw=np.where(same_identity[:,None],y[slots,gg],np.nan)
    pairs=[]
    for metric in (0,1):
        pred=np.zeros((len(gg),2),np.float32)
        for yy in np.unique(dates):
            i=dates==yy
            pred[i]=bases[yy][t[i],gg[i]][:,[metric,metric+2]]
        values=raw[:,[metric,metric+2]]-pred
        starts=cal[slots,0]
        stops=cal[slots,metric+1]
        onset=chunk["onset_day"].to_numpy()
        low=chunk["low_day"].to_numpy()
        rewet=chunk["rewet_day"].to_numpy()
        dry_end=chunk["dry_end_day"].to_numpy()
        upcoming=chunk["next_onset_day"].to_numpy()
        past=chunk["previous_low_spell_end"].to_numpy()
        phase=np.select([(stops<=onset)&(starts>=past), (starts>=onset)&(stops<=low),
            (starts>=low)&(stops<=dry_end),(starts>=rewet)&(stops<=upcoming)],
            ["pre","intensification","low","post"],default="mixed_or_other_event")
        sub=chunk[["hydro_event_id","grid_id","block_2","region","drought_type","anchor"]].copy()
        sub=sub.rename(columns={"hydro_event_id":"event_id","drought_type":"event_type"})
        sub["year"]=year
        sub["metric"]="evi" if metric==0 else "gpp"
        sub["bin"]=bins[events,time]
        sub["relative_start"]=offsets[events,time]
        sub["relative_end"]=stops-m[events]
        sub["cross_bin_window"]=np.floor_divide(stops-m[events]-1,8)!=sub.bin.to_numpy()
        sub["duration"]=stops-starts
        sub["phase"]=phase
        sub["anomaly_nf"]=values[:,0];sub["anomaly_pf"]=values[:,1]
        sub["pair_anomaly"]=values[:,1]-values[:,0]
        pairs.append(sub)
    return pairs


def run():
    DEST.mkdir(parents=True,exist_ok=True)
    assert (PACK/"receipt.json").exists()
    y=np.load(PACK/"ecology.npy",mmap_mode="r")
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    grid=pd.Index(np.load(PACK/"grid_ids.npy",allow_pickle=False))
    ev=load_events("r01")
    result=[];phases=[];all_distinct=0
    for year in OPENED:
        written=DEST/f"year={year}"
        current=written/"summary.csv"
        if current.exists():
            result.append(pd.read_csv(current))
            phases.append(pd.read_csv(written/"phase.csv"))
            continue
        near=[key for key in (year-1,year,year+1) if key in OPENED]
        bases={yr:reference_fits(y,yr,cal)[0]["median"] for yr in near}
        collected=[]
        base=ev[ev.year.eq(year)].copy()
        # Each anchor itself remains actual. Legal adjacent calendar years are
        # available when needed. Sealed targets can never enter positions.
        base["onset_day"]=START[base.onset_idx]
        base["low_day"]=START[base.dry_idx]
        base["dry_end_day"]=START[base.stop_idx]
        base["rewet_day"]=END[base.stop_idx]
        base["next_onset_day"]=np.r_[START,END[-1]][base.next_onset]
        base["previous_low_spell_end"]=np.r_[START,END[-1]][base.previous_stop]
        positions=np.flatnonzero(np.isin(cal[:,3],near))
        for anchor,column in zip(ANCHORS,("onset_day","low_day","rewet_day")):
            use=base.assign(anchor=anchor,anchor_day=base[column])
            for first in range(0,len(use),2048):
                f=use.iloc[first:first+2048]
                site=grid.get_indexer(f.grid_id)
                assert (site>=0).all()
                collected+=window_events(f,positions,site,cal,y,bases,year)
        data=pd.concat(collected,ignore_index=True)
        obs=data[["anomaly_nf","anomaly_pf","pair_anomaly"]].notna().any(axis=1)
        data=data.loc[obs].copy()
        assert not data.empty
        parquet_atomic(data,written/"trajectories.parquet")
        r=[]
        for k in ["anomaly_nf","anomaly_pf","pair_anomaly"]:
            r+=summarize(data,k,"available")
        # Pre-registered six central bins; hold the event cohort identical over
        # those bins. All 16 available bins are reported independently.
        keys=["event_id","anchor","metric"]
        central=data[data.bin.between(-3,2)&data.pair_anomaly.notna()]
        fixed=central.groupby(keys,observed=True).bin.nunique().ge(6).rename("all_central").reset_index()
        fixed=fixed[fixed.all_central][keys]
        if not fixed.empty:
            q=data.merge(fixed,on=keys,validate="many_to_one")
            q=q[q.bin.between(-3,2)&q.pair_anomaly.notna()]
            for k in ["anomaly_nf","anomaly_pf","pair_anomaly"]:
                r+=summarize(q,k,"fixed_pair_central_6_bins")
        result.append(pd.DataFrame(r).assign(year=year))
        support=data.groupby(["event_type","metric","anchor","phase","bin"],observed=True).agg(
             observed=("event_id","size"),events=("event_id","nunique"),grids=("grid_id","nunique"),
             blocks=("block_2","nunique"),mixed_time_bin=("cross_bin_window","sum"),
             anomaly_nf=("anomaly_nf","mean"),anomaly_pf=("anomaly_pf","mean"),paired=("pair_anomaly","mean")).reset_index()
        phases.append(support.assign(year=year))
        result[-1].to_csv(current,index=False)
        phases[-1].to_csv(written/"phase.csv",index=False)
        print("B02_NATIVE_TRAJECTORIES",year,len(data),len(fixed),flush=True)
    table=pd.concat(result,ignore_index=True)
    p=pd.concat(phases,ignore_index=True)
    table.to_csv(ROOT/"tables/event_trajectory_time_bins.csv",index=False)
    p.to_csv(DEST/"phase_support.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":len(table),"phases":len(p),"anchors":list(ANCHORS),
         "calendar":"Bins use native composite start relative to observed hydrology anchors; exact period support and mixed-bin flags retained. Sealed years excluded.",
         "cohort":"R01 accepted event ledger; comparison includes accessible adjacent calendar years for legal windows and a fixed cohort on six central bins.",
         "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    run()

