"""Numerically checked compiled producer for the remaining depth ledgers."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit, prange

from .common import ROOT, parquet_atomic, provenance, save_json, split_registry
from .events import identify
from .hydro import END, START, V1, WIDTH

STAGES=V1/"events_compiled"
NAMES=("right_censored","missing_recovery_support","unanchored","too_short","accepted")
KINDS=("unknown","SD","FD")
LAYERS=("layer1","layer2","layer3","shallow_0_28cm")


@njit(cache=True)
def positions(series,width,result):
    n=0;i=0;latest=-1;length=len(series)
    while i<length:
        p=series[i]
        if not np.isfinite(p):
            latest=-1;i+=1;continue
        if p>40:
            latest=i;i+=1;continue
        if p>20:
            i+=1;continue
        first=i;finish=first+1
        while finish<length and np.isfinite(series[finish]) and series[finish]<=20:
            finish+=1
        start=latest
        y=1981+(first if start<0 else start)//73
        if y>=1991:
            if result.shape[0]>0:
                status=0 if finish==length else 1 if not np.isfinite(series[finish]) else 2 if start<0 else 3 if finish-start<4 else 4
                m=first
                while m+1<finish and series[m+1]<=series[m]:
                    m+=1
                while m>first and series[m-1]==series[m]:
                    m-=1
                absolute=first
                dose=0.
                for j in range(first,finish):
                    if series[j]<series[absolute]:
                        absolute=j
                    dose+=(20.-series[j])*width[j]
                speed=(40.-series[m])/(m-start) if start>=0 else np.nan
                cross=(float(series[start])-float(series[first]))/(first-start) if start>=0 else np.nan
                high=-np.inf
                if start>=0:
                    for j in range(start,m):
                        high=max(high,series[j]-series[j+1])
                result[n,0]=start;result[n,1]=first;result[n,2]=m;result[n,3]=absolute
                result[n,4]=finish;result[n,5]=status;result[n,6]=2 if speed>=5 else 1 if start>=0 else 0
                result[n,7]=speed;result[n,8]=cross;result[n,9]=dose
                result[n,10]=high if np.isfinite(high) else np.nan
            n+=1
        latest=-1;i=finish
    return n


@njit(parallel=True,cache=True)
def count_depth(arr,width):
    result=np.zeros(arr.shape[0],np.int64)
    for k in prange(len(result)):
        result[k]=positions(arr[k],width,np.empty((0,11),np.float64))
    return result


@njit(parallel=True,cache=True)
def calculate(arr,width,prefix,out):
    for k in prange(len(prefix)-1):
        positions(arr[k],width,out[prefix[k]:prefix[k+1]])


def validation():
    grid=split_registry()
    rows=0
    rng=np.random.default_rng(240)
    selected=rng.choice(len(grid),size=24,replace=False)
    for layer in LAYERS:
        a=np.load(V1/"ranks"/f"{layer}_1981_2002.npy",mmap_mode="r").reshape(len(grid),-1)
        for i in selected:
            observed=a[i]
            expected=[x for x in identify(observed,"primary") if 1981+(x[0] if x[0]>=0 else x[1])//73>=1991]
            actual=np.empty((len(expected),11))
            assert positions(observed,WIDTH,actual)==len(expected)
            for j,(s,c,m,b,t,status,kind,speed,rate) in enumerate(expected):
                np.testing.assert_array_equal(actual[j,:7],[s,c,m,b,t,NAMES.index(status),KINDS.index(kind)])
                dose=float(np.dot(np.maximum(20-observed[c:t],0),WIDTH[c:t]))
                diff=np.diff(observed[s:m+1]) if s>=0 else []
                np.testing.assert_allclose(actual[j,7:],[speed,rate,dose,np.max(-diff) if len(diff) else np.nan],
                                           atol=2e-5,rtol=5e-6,equal_nan=True)
            rows+=len(expected)
    assert rows>1000
    STAGES.mkdir(parents=True,exist_ok=True)
    save_json(STAGES/"compiled_validation.json",{"status":"PASS","matching_hydrological_candidates":rows,"grids":len(selected),
        "depths":list(LAYERS),"verified":"Exact event indices, status and class, numerical speed, dose and largest drop.",
        "provenance":provenance([Path(__file__)])})
    print("A03_COMPILED_EQUIVALENT",rows,flush=True)


def build(layer):
    g=split_registry()
    a=np.load(V1/"ranks"/f"{layer}_1981_2002.npy",mmap_mode="r").reshape(len(g),-1)
    c=count_depth(a,WIDTH)
    prefix=np.r_[0,c.cumsum()]
    table=np.empty((prefix[-1],11),np.float64)
    calculate(a,WIDTH,prefix,table)
    positions_grid=np.repeat(np.arange(len(g)),c)
    s,u,m,j,t=table[:,:5].astype(np.int32).T
    safe=np.maximum(s,0)
    f=pd.DataFrame({"hydro_event_id":pd.Series(g.grid_id.to_numpy()[positions_grid]).str.cat(pd.Series(START[u]).astype(str),sep=":"),
       "grid_id":g.grid_id.to_numpy()[positions_grid],"region":g.region.to_numpy()[positions_grid],
       "block_2":g.block_2.to_numpy()[positions_grid],"year":1981+np.where(s>=0,s,u)//73,
       "onset_idx":s,"dry_idx":u,"first_minimum_idx":m,"absolute_minimum_idx":j,"stop_idx":t,
       "status":np.asarray(NAMES)[table[:,5].astype(int)],"drought_type":np.asarray(KINDS)[table[:,6].astype(int)],
       "speed_pp_pentad":table[:,7],"cross_speed_pp_pentad":table[:,8],
       "formation_days":np.where(s>=0,START[u]-START[safe],np.nan),
       "duration_days":np.where(s>=0,END[t-1]-START[safe],np.nan),"dry_pentads":t-u,
       "first_minimum_pct":a[positions_grid,m],"absolute_minimum_pct":a[positions_grid,j],
       "deficit_pct_days":table[:,9],"maximum_single_drop_pp":table[:,10],"depth":layer,"definition":"primary"})
    assert f.hydro_event_id.is_unique
    x=f.loc[f.status.eq("accepted")].sort_values(["grid_id","onset_idx"])
    previous=x.groupby("grid_id").stop_idx.shift()
    assert (previous.isna()|previous.le(x.onset_idx)).all()
    outfile=STAGES/f"{layer}_r01.parquet"
    parquet_atomic(f,outfile)
    save_json(outfile.with_suffix(".json"),{"status":"PASS","rows":len(f),"accepted":len(x),
             "depth":layer,"definition":"primary","scope":"Compiled implementation validated against original scalar scanner, separate staging namespace.",
             "provenance":provenance([Path(__file__)])})
    print("A03_COMPILED_DEPTH_COMPLETE",layer,len(f),len(x),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["validate",*LAYERS])
    p=parser.parse_args()
    validation() if p.command=="validate" else build(p.command)
