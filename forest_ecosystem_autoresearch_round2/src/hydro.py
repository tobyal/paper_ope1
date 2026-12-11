"""V1 depth-aware hydrology and climate on actual calendar pentads."""
import argparse
import csv
import fcntl
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .common import (BASE, CFG, DERIVED, ROOT, day, parquet_atomic, provenance, save_json,
                     sha, split_registry, verify_frozen)

YEARS=np.arange(1981,2021)
START=np.concatenate([day(f"{y}-01-01")+5*np.arange(73) for y in YEARS])
END=np.r_[START[1:],day("2021-01-01")]
WIDTH=END-START
WATER={
    "layer1":"volumetric_soil_water_layer_1",
    "layer2":"volumetric_soil_water_layer_2",
    "layer3":"volumetric_soil_water_layer_3",
    "rootzone":"rootzone_soil_moisture",
}
OTHERS={
    "temperature_c":"temperature_c_mean",
    "vpd_kpa":"vpd_kpa_mean",
    "precipitation_mm":"precipitation_mm_sum",
    "radiation_mj":"solar_radiation_mj_sum",
    "dewpoint_k":"dewpoint_temperature_2m_mean",
}
FIELDS={**{k:v+"_mean" for k,v in WATER.items()}, **OTHERS}
PCTS=(*WATER,"shallow_0_28cm","temperature_c","vpd_kpa","precipitation_mm")
V1=DERIVED/"V1_HYDRO"


def year_positions(year,pentad):
    slot=np.asarray(pentad,dtype=int)-1
    if not ((slot>=0)&(slot<73)).all():
        raise ValueError("Pentad slots outside actual calendar")
    return (year-1981)*73+slot


def read_year(year,registry):
    """Physically read frozen variables with an isolated per-year cache lock."""
    store=V1/"source_cache"
    store.mkdir(parents=True,exist_ok=True)
    file=store/f"{year}.npz"
    proof=store/f"{year}.json"
    with (store/f".{year}.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if file.exists() and proof.exists():
            from .common import read_json
            rec=read_json(proof)
            if rec["source_cache_sha256"]!=sha(file) or rec["frozen_version_sha256"]!=provenance()["stage1c_version_sha256"]:
                raise ValueError(f"Verified source cache altered or stale for {year}")
            return file
        paths=sorted((BASE/"hydrology_pentad"/f"year={year}").glob("*.parquet"))
        assert len(paths)==34
        names=list(FIELDS);idx=pd.Index(registry.grid_id)
        block=np.full((len(registry),73,len(names)),np.nan,dtype=np.float64)
        seen=np.zeros((len(registry),73),dtype=bool)
        cols=["grid_id","pentad","period_start","period_end","period_days","calendar_complete",
              *FIELDS.values(),*[v+"_valid_days" for v in WATER.values()]]
        for path in paths:
            fl=pq.ParquetFile(path).read(columns=cols,use_threads=False).to_pandas()
            rows=idx.get_indexer(fl.grid_id)
            slot=fl.pentad.to_numpy()-1
            pos=year_positions(year,fl.pentad)
            assert (rows>=0).all() and not fl.duplicated(["grid_id","pentad"]).any()
            assert not seen[rows,slot].any()
            assert np.array_equal(day(fl.period_start),START[pos]) and np.array_equal(day(fl.period_end)+1,END[pos])
            assert np.array_equal(fl.period_days,WIDTH[pos])
            assert fl.calendar_complete.all()
            for w,prefix in WATER.items():
                good=fl[prefix+"_valid_days"].eq(fl.period_days)
                assert fl.loc[~good,FIELDS[w]].isna().all()
                assert fl.loc[good,FIELDS[w]].between(0,1).all()
            seen[rows,slot]=True
            block[rows,slot,:]=fl[list(FIELDS.values())].to_numpy()
        assert seen.all()
        shallow=block[:,:,0]*.25+block[:,:,1]*.75
        w=block[:,:,0]*.07+block[:,:,1]*.21+block[:,:,2]*.72
        valid=np.isfinite(w)&np.isfinite(block[:,:,3])
        assert np.allclose(w[valid],block[:,:,3][valid],atol=1e-7,rtol=1e-7)
        # Percentiles and weights use Float64 source values; raw missing remains NaN.
        tmp=file.with_name(f".{file.name}.{os.getpid()}.npz")
        np.savez(tmp,values=block,shallow=shallow,grid_id=registry.grid_id.to_numpy(dtype=str))
        tmp.replace(file)
        save_json(proof,{"year":int(year),"rows":len(registry)*73,
                         "source_cache_sha256":sha(file),"frozen_version_sha256":provenance()["stage1c_version_sha256"]})
        print("V1_SOURCE_YEAR",year,len(registry)*73,flush=True)
        return file


def all_sources(grid):
    workers=int(os.getenv("R2_HYDRO_READERS","3"))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        return list(executor.map(lambda y:read_year(int(y),grid),YEARS))


def midrank(history,target,minimum_fraction=.85):
    """Exact same-pentad empirical percentile with explicit missingness."""
    count=np.isfinite(history).sum(axis=-2)
    value=np.asarray(target)[...,None,:]
    less=(history<value).sum(axis=-2)
    equal=(history==value).sum(axis=-2)
    pct=100*(less+.5*equal)/np.maximum(count,1)
    return np.where(
        (count>=np.ceil(minimum_fraction*history.shape[-2])) & np.isfinite(target),pct,np.nan)


def ranks_source(files,grid,field,reference):
    lo,hi=reference
    table=np.empty((len(grid),len(YEARS),73),np.float64)
    for i,f in enumerate(files):
        with np.load(f,allow_pickle=False) as arrays:
            assert np.array_equal(arrays["grid_id"],grid.grid_id)
            table[:,i]=arrays["shallow"] if field=="shallow_0_28cm" else arrays["values"][:,:,list(FIELDS).index(field)]
    dst=V1/"ranks"/f"{field}_{lo}_{hi}.npy"
    dst.parent.mkdir(exist_ok=True)
    receipt=dst.with_suffix(".json")
    if receipt.exists() and dst.exists():
        from .common import read_json
        assert read_json(receipt)["sha256"]==sha(dst),dst
        return dst
    tmp=dst.with_name(f".{dst.name}.{os.getpid()}.tmp.npy")
    target=np.lib.format.open_memmap(tmp,mode="w+",dtype=np.float32,shape=table.shape)
    ref=(YEARS>=lo)&(YEARS<=hi)
    for left in range(0,len(grid),256):
        part=table[left:left+256]
        hist=part[:,ref]
        for yi in range(len(YEARS)):
            target[left:left+256,yi]=midrank(hist,part[:,yi])
    target.flush()
    del target
    tmp.replace(dst)
    save_json(receipt,{"field":field,"reference":[lo,hi],"sha256":sha(dst),"units":"percentile points"})
    print("V1_RANKS_READY",field,lo,hi,flush=True)
    return dst


def publish_v1(files,ranks,grid):
    specs=list(FIELDS)+["shallow_0_28cm"]
    for y,path in zip(YEARS,files):
        dest=V1/f"year={int(y)}"/"pentads.parquet"
        if dest.exists():
            continue
        ix=np.arange((int(y)-1981)*73,(int(y)-1980)*73)
        with np.load(path,allow_pickle=False) as arrays:
            source=arrays["values"]
            shallow=arrays["shallow"]
        out=pd.DataFrame({"grid_id":np.repeat(grid.grid_id.to_numpy(),73),
                          "pentad":np.tile(np.arange(1,74,dtype=np.int8),len(grid)),
                          "period_start":np.tile(START[ix].astype("datetime64[D]"),len(grid)),
                          "period_end_exclusive":np.tile(END[ix].astype("datetime64[D]"),len(grid)),
                          "days":np.tile(WIDTH[ix].astype(np.int8),len(grid))})
        for i,k in enumerate(specs):
            out[k]=shallow.ravel() if k=="shallow_0_28cm" else source[:,:,i].ravel()
        for name,file in ranks.items():
            out[name]=np.load(file,mmap_mode="r")[:,int(y)-1981,:].ravel()
        parquet_atomic(out,dest)
        print("V1_GRID_PENTADS_PUBLISHED",int(y),len(out),flush=True)


def prepare():
    verify_frozen()
    grid=split_registry()
    files=all_sources(grid)
    ranks={f"{k}_percentile_fixed":ranks_source(files,grid,k,CFG["water"]["reference_fixed"]) for k in PCTS}
    ranks["rootzone_percentile_historical"]=ranks_source(files,grid,"rootzone",CFG["water"]["reference_historical"])
    publish_v1(files,ranks,grid)
    out=ROOT/"runs/P2/V1_HYDRO/receipt.json"
    save_json(out,{"status":"PASS","rows":len(grid)*40*73,"partitions":40,
                   "hydro_event_key":"The event extension under A is a separate normalized view.",
                   "year_interval":[1981,2020],"grid_count":len(grid),"provenance":provenance([Path(__file__)])})
    print("V1_COMPLETE",len(grid)*40*73,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["prepare"])
    prepare()
