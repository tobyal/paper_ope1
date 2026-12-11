"""V2 event endpoints on native ecological supports and explicit masks."""
import argparse
from pathlib import Path
import warnings

import numpy as np
import pandas as pd

from .common import CFG, DERIVED, OPENED, PRIOR, ROOT, day, parquet_atomic, provenance, save_json
from .hydro import END, START, V1
from .sequence_data import PACK, TARGETS
from .panel import V3

RESULT=DERIVED/"V2_EVENT"
EVENTS=V1/"events"
ORIGINAL=PRIOR/"runs/completion_r03/tables/hydro_events_fixed.parquet"
SUBSET=PRIOR/"runs/extension_r04/tables/strict_fd_events.parquet"
WINDOWS=tuple(CFG["ecology"]["windows_days"])
PHASES=("pre","dry","post")


def reference_fits(y,target_year,calendar):
    years=sorted(set(calendar[:,3])&set(range(2003,2015))-{target_year})
    selected=[np.asarray(y[calendar[:,3]==year]) for year in years]
    a=np.stack(selected)
    observed=np.isfinite(a)
    count=observed.sum(axis=0)
    enough=count>=CFG["ecology"]["minimum_reference_years"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",RuntimeWarning)
        median=np.nanmedian(a,axis=0)
        mean=np.nanmean(a,axis=0)
    ordered=np.sort(a,axis=0)
    q=[]
    for prob in (.25,.75):
        rank=np.maximum(count-1,0)*prob
        lo=np.floor(rank).astype(int);hi=np.ceil(rank).astype(int)
        x=np.take_along_axis(ordered,lo[None],axis=0)[0]
        z=np.take_along_axis(ordered,hi[None],axis=0)[0]
        q.append(x+(z-x)*(rank-lo))
    # Periodic linear basis. Fit independently by grid and forest-metric, with
    # equal support to the leave-year-out nonparametric comparisons.
    fraction=2*np.pi*np.arange(46)/46
    X=np.column_stack([np.ones(46),np.cos(fraction),np.sin(fraction),
                      np.cos(2*fraction),np.sin(2*fraction)])
    result=[]
    for i in range(4):
        mask=observed[:,:,:,i].sum(axis=0)
        total=np.nansum(a[:,:,:,i],axis=0)
        gram=np.einsum("sg,si,sj->gij",mask,X,X,optimize=True)
        reg=np.diag([1e-6,4,4,4,4])
        b=np.einsum("sg,si->gi",total,X)
        coef=np.linalg.solve(gram+reg[None,:,:],b[:,:,None])[:,:,0]
        result.append(X@coef.T)
    harmonic=np.stack(result,axis=2)
    robust=(q[1]-q[0])/1.349
    robust=np.where(enough&(robust>1e-6),robust,np.nan)
    values={name:np.where(enough,f,np.nan).astype(np.float32) for name,f in
            [("median",median),("mean",mean),("harmonic",harmonic)]}
    return values,robust.astype(np.float32),years


def load_events(scope):
    cols=["hydro_event_id","grid_id","region","block_2","year","onset_idx","dry_idx","stop_idx","status",
          "drought_type","dry_pentads"]
    if scope=="independent":
        f=pd.read_parquet(EVENTS/"rootzone_alternative.parquet",columns=cols)
    else:
        f=pd.read_parquet(ORIGINAL,columns=cols)
    f=f[f.status.eq("accepted")].sort_values(["grid_id","dry_idx"])
    f["next_onset"]=f.groupby("grid_id").onset_idx.shift(-1).fillna(len(START)).astype(int)
    f["previous_stop"]=f.groupby("grid_id").stop_idx.shift().fillna(0).astype(int)
    if scope=="strict":
        used=pd.read_parquet(SUBSET,columns=["hydro_event_id"])
        f=f[f.hydro_event_id.isin(used.hydro_event_id)]
    f=f[f.year.isin(OPENED)].copy()
    assert f.hydro_event_id.is_unique
    return f


def pack_support(values,valid):
    n=valid.sum(axis=1)
    x=np.where(valid,values,0).sum(axis=1)
    mean=np.divide(x,n,out=np.full(x.shape,np.nan,dtype=np.float32),where=n>0)
    return n,mean


def windows(f,k):
    start=START[f.onset_idx]
    low=START[f.dry_idx]
    end=START[f.stop_idx]
    rewet=END[f.stop_idx]
    later=np.r_[START,END[-1]][f.next_onset]
    # The source recovery pentad itself is a mixed phase.
    return {"pre":(start-k,start),
            "dry":(low,np.minimum(end,low+k)),
            "post":(rewet,np.minimum(rewet+k,later))}


def day_ranges(calendar, left, right):
    start=calendar[:,0]
    ends=calendar[:,[1,2,1,2]]
    return ((start[None,:,None]>=left[:,None,None])
            &(ends[None,:,:]<=right[:,None,None])
            &(right>left)[:,None,None])


def phase_table(f,observed,cal,index,anomaly,scale,scope):
    event=f.copy()
    site=index.get_indexer(f.grid_id)
    assert (site>=0).all()
    actual=observed[:,site].transpose(1,0,2)
    strategies={k:actual-v[:,site].transpose(1,0,2) for k,v in anomaly.items()}
    std=scale[:,site].transpose(1,0,2)
    rec=[]
    for k in range(4):
        et=event[["hydro_event_id","grid_id","region","block_2","year","drought_type","dry_pentads"]].copy()
        et["definition"]=scope
        et["forest_type"]="natural" if k<2 else "planted"
        et["metric"]="evi" if k%2==0 else "gpp"
        et["unit"]="EVI" if k%2==0 else "kg C m-2 day-1"
        et["hydro_dry_onset"]=START[f.dry_idx]
        et["hydro_recovery_period_end_exclusive"]=END[f.stop_idx]
        et["source_scope"]="Retrospective after acquisition; any 2015–2016 ecological targets remain sealed."
        rec.append(et.to_dict("series"))
    width=cal[:,[1,2,1,2]]-cal[:,0,None]
    mod=1<<np.arange(46,dtype=np.uint64)
    for horizon in WINDOWS:
        for phase,(start,stop) in windows(f,horizon).items():
            qualified=day_ranges(cal,start,stop)&np.isfinite(actual)
            label=f"{phase}_{horizon}"
            accepted=qualified&np.isfinite(strategies["median"])
            paired=accepted & accepted[:,:,[2,3,0,1]]
            qcount=qualified.sum(axis=1)
            i_n,raw_mean=pack_support(actual,qualified)
            n,mean=pack_support(strategies["median"],paired)
            _,actual_pair=pack_support(actual,paired)
            _,std_dev=pack_support(strategies["median"]/std,paired&np.isfinite(std)&(std>0))
            observed_days=(paired*width).sum(axis=1)
            bits=(paired*mod[None,:,None]).sum(axis=1)
            absolute=np.where(paired,strategies["median"],np.inf).min(axis=1)
            absolute=np.where(n>0,absolute,np.nan)
            gpp_integral=np.where(paired,strategies["median"]*width,0).sum(axis=1)
            for j,x in enumerate(rec):
                x[label+"_individual_observed"]=i_n[:,j]
                x[label+"_individual_raw_mean"]=raw_mean[:,j]
                x[label+"_pair_count"]=n[:,j]
                x[label+"_pair_raw_mean"]=actual_pair[:,j]
                x[label+"_pair_mask"]=bits[:,j]
                x[label+"_median_anomaly"]=mean[:,j]
                x[label+"_median_least_anomaly"]=absolute[:,j]
                x[label+"_standardized"]=std_dev[:,j]
                x[label+"_observed_days"]=observed_days[:,j]
                if j%2:
                    x[label+"_observed_gpp_integral"]=np.where(n[:,j]>0,gpp_integral[:,j],np.nan)
                x[label+"_covered_horizon_days"]=np.maximum(0,stop-start)
            # Other baselines are evaluated on common valid pair slots as well
            # as their own natural coverage, without letting sample changes
            # masquerade as changes in response.
            for name in ("mean","harmonic"):
                v=strategies[name]
                natural=qualified&np.isfinite(v)
                n_nat=natural&natural[:,:,[2,3,0,1]]
                compare=paired&n_nat
                n_common,m=pack_support(v,compare)
                _,r01=pack_support(strategies["median"],compare)
                for j,x in enumerate(rec):
                    x[label+f"_{name}_same"]=m[:,j]
                    x[label+f"_{name}_same_n"]=n_common[:,j]
                    x[label+f"_median_on_{name}_same"]=r01[:,j]
                    x[label+f"_{name}_natural_n"]=n_nat.sum(axis=1)[:,j]
    return pd.concat([pd.DataFrame(x) for x in rec],ignore_index=True)


def main():
    assert (PACK/"receipt.json").exists()
    assert (EVENTS/"rootzone_alternative.json").exists()
    RESULT.mkdir(parents=True,exist_ok=True)
    eco=np.load(PACK/"ecology.npy",mmap_mode="r")
    grid=pd.Index(np.load(PACK/"grid_ids.npy",allow_pickle=False))
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    found=[]
    sources={style:load_events(style) for style in ("r01","strict","independent")}
    for year in OPENED:
        use=cal[:,3]==year
        near=eco[use]
        base,scale,years=reference_fits(eco,year,cal)
        for name,ledger in sources.items():
            dest=RESULT/f"definition={name}"/f"year={year}"/"events.parquet"
            if dest.exists():
                from .common import read_json
                found.append(read_json(dest.parent/"receipt.json"))
                continue
            f=ledger[ledger.year.eq(year)]
            if f.empty:
                continue
            frames=[]
            for i in range(0,len(f),2048):
                frames.append(phase_table(f.iloc[i:i+2048],near,cal[use],grid,base,scale,name))
            event=pd.concat(frames,ignore_index=True)
            assert not event.duplicated(["hydro_event_id","definition","forest_type","metric"]).any()
            parquet_atomic(event,dest)
            meta={"year":year,"definition":name,"rows":len(event),"hydrological_events":len(f),
                  "baseline_fit_years":years,"embargoed_targets_read":False,
                  "dry_32_paired_two":int(event.dry_32_pair_count.ge(2).sum())}
            save_json(dest.parent/"receipt.json",meta)
            found.append(meta)
            print("R2_EVENT_VIEW_YEAR",meta,flush=True)
    pd.DataFrame(found).to_csv(RESULT/"cohort_counts.csv",index=False)
    save_json(ROOT/"runs/P2/V2_EVENT/receipt.json",{"status":"PASS","rows":sum(r["rows"] for r in found),
      "partitions":len(found),"baselines":["median","mean","harmonic"],
      "windows_days":list(WINDOWS),"provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    main()
