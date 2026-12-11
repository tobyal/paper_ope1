"""Reusable memory-mapped tensor views for T2 and strict T3."""
import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd

from .common import BASE, DERIVED, EMBARGO, OPENED, ROOT, day, parquet_atomic, provenance, save_json, sha, split_registry
from .hydro import read_year
from .panel import V3, weather_for_periods

PACK=DERIVED/"sequence_arrays_v1"
YEARS=np.arange(2003,2021)
WEATHER=["rootzone_mean","shallow_0_28cm_mean","layer1_mean","layer2_mean","layer3_mean",
         "temperature_c_mean","vpd_kpa_mean","precipitation_mm_sum","radiation_mj_sum","dewpoint_k_mean"]
BACKGROUND=["latitude","longitude","mean_elevation_nf","mean_elevation_pf","area_nf_million_m2",
            "area_pf_million_m2","prior_loss_nf","prior_loss_pf","prior_fire_nf","prior_fire_pf"]
TARGETS=["evi_nf","gpp_nf","evi_pf","gpp_pf"]


def mappings():
    grid=split_registry()
    grid_index=pd.Index(grid.grid_id)
    return grid,grid_index


def pack():
    grid,grid_index=mappings()
    assert (ROOT/"runs/P1/provenance_embargo/receipt.json").exists()
    PACK.mkdir(parents=True,exist_ok=True)
    ready=PACK/"receipt.json"
    if ready.exists():
        print("SEQUENCE_REUSE",ready,flush=True)
        return
    n=len(grid)
    calendar=np.empty((len(YEARS)*46,4),dtype=np.int32)  # start, EVI end, GPP end, year
    weather=np.lib.format.open_memmap(PACK/"weather.npy",mode="w+",dtype=np.float32,shape=(len(calendar),n,len(WEATHER)+3))
    eco=np.lib.format.open_memmap(PACK/"ecology.npy",mode="w+",dtype=np.float32,shape=(len(calendar),n,4))
    stat=np.lib.format.open_memmap(PACK/"context.npy",mode="w+",dtype=np.float32,shape=(len(YEARS),n,len(BACKGROUND)))
    area=np.lib.format.open_memmap(PACK/"area.npy",mode="w+",dtype=np.float32,shape=(len(YEARS),n,2))
    echo=[]
    for yi,y in enumerate(YEARS):
        start=day(f"{y}-01-01")+np.arange(46)*8
        end=np.minimum(start+8,day(f"{y+1}-01-01"))
        end_evi=end.copy();end_gpp=end.copy()
        year_ecology=np.full((46,n,4),np.nan,np.float32)
        bg=np.full((n,len(BACKGROUND)),np.nan,np.float32)
        weights=np.zeros((n,2),np.float32)
        bg[:,0:2]=grid[["latitude","longitude"]].to_numpy()
        if y in OPENED:
            src=V3/f"year={int(y)}"/"panel.parquet"
            if not src.exists():
                raise FileNotFoundError(src)
            f=pd.read_parquet(src,columns=["grid_id","forest_type","slot","period_start_day","evi_period_end_exclusive",
                "gpp_period_end_exclusive","individual_evi","individual_gpp","target_area_m2",
                "elevation_mean","prior_loss_fraction","prior_jun_sep_fire_monthly_fraction_sum"])
            g=grid_index.get_indexer(f.grid_id)
            s=f.slot.to_numpy(dtype=int)
            assert (g>=0).all() and np.array_equal(f.period_start_day,start[s])
            assert not f.duplicated(["grid_id","slot","forest_type"]).any()
            frozen_cal=f[["slot","evi_period_end_exclusive","gpp_period_end_exclusive"]].drop_duplicates()
            frozen_cal=frozen_cal.sort_values("slot")
            assert np.array_equal(frozen_cal.slot,np.arange(46))
            end_evi=frozen_cal.evi_period_end_exclusive.to_numpy()
            end_gpp=frozen_cal.gpp_period_end_exclusive.to_numpy()
            for typ,k in [("natural",0),("planted",1)]:
                is_type=f.forest_type.eq(typ)
                gg=g[is_type];ss=s[is_type]
                year_ecology[ss,gg,2*k:2*k+2]=f.loc[is_type,["individual_evi","individual_gpp"]].to_numpy()
                first=is_type&(s==0)
                gg=g[first]
                weights[gg,k]=f.loc[first,"target_area_m2"]/1e6
                bg[gg,k+2]=f.loc[first,"elevation_mean"]
                bg[gg,k+4]=weights[gg,k]
                bg[gg,k+6]=f.loc[first,"prior_loss_fraction"]
                bg[gg,k+8]=f.loc[first,"prior_jun_sep_fire_monthly_fraction_sum"]
        else:
            assert y in EMBARGO   # Never access that directory's target bytes here.
        cloud=read_year(int(y),grid)
        weather_data,_=weather_for_periods(int(y),start,end_gpp,grid,cloud)
        x=np.stack([weather_data[k].T for k in WEATHER],axis=2)
        doy=start-day(f"{y}-01-01")
        seas=np.column_stack([np.sin(2*np.pi*doy/365.25),np.cos(2*np.pi*doy/365.25),end_gpp-start])
        x=np.concatenate([x,np.broadcast_to(seas[:,None,:],(46,n,3))],axis=2)
        sl=slice(yi*46,(yi+1)*46)
        weather[sl]=x
        eco[sl]=year_ecology
        stat[yi]=bg
        area[yi]=weights
        calendar[sl]=np.column_stack([start,end_evi,end_gpp,np.repeat(y,46)])
        counts=[int(np.isfinite(year_ecology[:,:,j]).sum()) for j in range(4)]
        echo.append((int(y),counts))
        print("R2_SEQUENCE_PACK_YEAR",y,counts,flush=True)
    for a in (weather,eco,stat,area):
        a.flush()
    np.save(PACK/"calendar.npy",calendar,allow_pickle=False)
    np.save(PACK/"grid_ids.npy",grid.grid_id.to_numpy(dtype=str),allow_pickle=False)
    parquet_atomic(grid,PACK/"grid_registry.parquet")
    save_json(ready,{"status":"PASS","weather":WEATHER+["season_sin","season_cos","source_composite_days"],
        "context":BACKGROUND,"targets":TARGETS,"years":YEARS.tolist(),"grid_counts":len(grid),
        "observation_counts":echo,"embargo_has_no_ecology":True,"provenance":provenance([Path(__file__)])})


def background_for_issue(static,time,site):
    return np.asarray(static[time//46,site],dtype=np.float32)


def historical_eco(y,calendar,time,site,lags):
    """Only observations whose distinct support ended by the forecast issue."""
    t=time[:,None]-lags
    safe=np.maximum(0,t)
    values=np.asarray(y[safe,site[:,None]],dtype=np.float32)
    ends=calendar[safe][:,:,[1,2,1,2]]
    issue=calendar[time,0]
    valid=(t>=0)[:,:,None] & (ends<=issue[:,None,None]) & np.isfinite(values)
    data=np.where(valid,values,np.nan)
    age=np.full_like(values,100.,dtype=np.float32)
    last=np.full((len(time),4),-10000,dtype=np.int32)
    for k in range(len(lags)):
        d=calendar[safe[:,k],0,None]
        age[:,k]=np.minimum(100.,np.maximum(0.,d-last))
        last=np.where(valid[:,k],ends[:,k],last)
    return data,valid,age


def legal_target_windows(cal,task,horizon):
    valid=[]
    for t in range(len(cal)-horizon+1):
        window=cal[t:t+horizon]
        y=int(cal[t,3])
        if y in EMBARGO:
            continue
        if not np.all(window[:,3]==y):
            continue
        if np.max(window[:,1:3])>day(f"{y+1}-01-01"):
            continue
        if task=="T3" and t==0:
            continue
        valid.append(t)
    return np.asarray(valid,dtype=int)


if __name__=="__main__":
    pack()
