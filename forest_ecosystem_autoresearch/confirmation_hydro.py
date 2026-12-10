"""Fixed-reference hydrology for the registered R02 held-out comparisons."""
import argparse
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from common import BASE, META, ROOT, days, grids, json_atomic, parquet_atomic, require_frozen, sha
from hydro import candidates

RUN = ROOT/"runs"/"confirmation_r02"
YEARS = np.arange(1981,2021)
START = np.concatenate([days(f"{y}-01-01")+5*np.arange(73) for y in YEARS])
END = np.r_[START[1:],days("2021-01-01")]-1
FIELD = "rootzone_soil_moisture"


def registration():
    receipt = RUN/"registration.json"
    expected = {"confirmation_protocol":sha(ROOT/"confirmation_protocol.json"),
                "discovery_protocol":sha(ROOT/"protocol.json"),
                "dataset_version":sha(META/"dataset_version.json"),
                "split_registry":sha(ROOT/"split_registry.parquet"),
                "discovery_report_receipt":sha(ROOT/"runs/discovery/tables/report_complete.json")}
    if receipt.exists():
        old=json.loads(receipt.read_text())
        if old["hashes"]!=expected:
            raise RuntimeError("R02 was already registered with different inputs or protocol")
        return
    RUN.mkdir(parents=True,exist_ok=True)
    json_atomic(receipt,{"utc":dt.datetime.now(dt.timezone.utc).isoformat(),"hashes":expected,
        "holdout_outcomes_read_by_r02_at_registration":False,
        "code":{name:sha(ROOT/name) for name in ("confirmation_hydro.py","hydro.py","common.py")}})
    print("CONFIRMATION_REGISTERED",expected["confirmation_protocol"],flush=True)


def internal_contract():
    results=[]
    for year in (2015,2016):
        paths=sorted((BASE/"ecological_timeseries"/f"year={year}").glob("*.parquet"))
        assert len(paths)==46
        for i,p in enumerate(paths):
            file=pq.ParquetFile(p)
            needed={"group_index","forest_map_year","period_start","gpp_period_end",
                    "eligible_at_map_year","gpp_sufficient_valid_forest_area","gpp_daily_mean"}
            assert needed<=set(file.schema_arrow.names) and file.metadata.num_rows==47539
            assert p.stem==str((days(f"{year}-01-01")+i*8).astype("datetime64[D]"))
        results.append({"year":year,"partitions":len(paths),"schema":"PASS",
                        "outcome_values_loaded":False})
    json_atomic(RUN/"internal_contract.json",results)


def climate(grid):
    dest=RUN/"climate_cache"
    dest.mkdir(exist_ok=True)
    index=pd.Index(grid.grid_id)
    columns=["grid_id","pentad","period_start","period_end","period_days","calendar_complete",
             FIELD+"_valid_days",FIELD+"_mean"]

    def year_array(year):
        path=dest/f"{year}.npy"
        if path.exists():
            a=np.load(path,allow_pickle=False)
            assert a.shape==(len(grid),73)
            return a
        paths=sorted((BASE/"hydrology_pentad"/f"year={year}").glob("*.parquet"))
        assert len(paths)==34
        a=np.full((len(grid),73),np.nan,dtype=np.float64)
        seen=np.zeros_like(a,dtype=bool)
        for part in paths:
            f=pq.ParquetFile(part).read(columns=columns,use_threads=False).to_pandas()
            row=index.get_indexer(f.grid_id); slot=f.pentad.to_numpy()-1
            assert (row>=0).all() and ((slot>=0)&(slot<73)).all()
            assert not f.duplicated(["grid_id","pentad"]).any() and not seen[row,slot].any()
            ix=(year-1981)*73+slot
            assert np.array_equal(days(f.period_start),START[ix])
            assert np.array_equal(days(f.period_end),END[ix])
            assert (f.period_days.to_numpy()==END[ix]-START[ix]+1).all()
            val=f[FIELD+"_mean"].to_numpy()
            ok=(f.calendar_complete & f[FIELD+"_valid_days"].eq(f.period_days)).to_numpy()
            assert not np.isfinite(val[~ok]).any() and np.all((val[ok]>=0)&(val[ok]<=1))
            a[row,slot]=val
            seen[row,slot]=True
        assert seen.all()
        tmp=dest/f".{year}.tmp.npy"
        np.save(tmp,a,allow_pickle=False); tmp.replace(path)
        print("CONFIRMATION_HYDRO_INPUT",year,flush=True)
        return a

    with ThreadPoolExecutor(max_workers=4) as workers:
        return np.stack(list(workers.map(year_array,YEARS)),axis=1)


def fixed_ranks(matrix):
    assert matrix.shape[1:]==(40,73)
    results=np.full((len(matrix),18*73),np.nan,np.float32)
    for left in range(0,len(matrix),192):
        patch=matrix[left:left+192]
        ref=patch[:,:22]
        target=patch[:,22:]
        available=np.isfinite(ref).sum(axis=1)
        count=np.maximum(1,available)
        for i in range(18):
            t=target[:,i:i+1]
            below=(ref<t).sum(axis=1)
            equal=(ref==t).sum(axis=1)
            results[left:left+192,i*73:(i+1)*73]=np.where(
                (available>=19)&np.isfinite(t[:,0]),100*(below+.5*equal)/count,np.nan)
    return results


def extract(grid, scores):
    offset=22*73
    rows=[]
    for g,sequence in zip(grid.itertuples(index=False),scores):
        for onset,dry,minimum,stop,status,recovered in candidates(sequence):
            if onset<0:
                if np.isfinite(sequence[dry]):
                    rows.append((g.grid_id,g.region,g.block_2,g.block_4,g.space_reserved,
                                 -1,dry+offset,stop+offset,int(YEARS[22+dry//73]),
                                 f"{g.grid_id}:{START[dry+offset]}",status,"unknown",stop-dry,np.nan))
                continue
            slope=(40-float(sequence[minimum]))/(minimum-onset)
            rows.append((g.grid_id,g.region,g.block_2,g.block_4,g.space_reserved,
                         onset+offset,dry+offset,stop+offset,int(YEARS[22+onset//73]),
                         f"{g.grid_id}:{START[dry+offset]}",status,
                         "FD" if slope>=5 else "SD",stop-dry,slope))
    names=["grid_id","region","block_2","block_4","space_reserved","onset_idx","dry_idx","stop_idx",
           "year","hydro_event_id","status","drought_type","dry_pentads","speed_pp_per_pentad"]
    f=pd.DataFrame.from_records(rows,columns=names)
    assert f.hydro_event_id.is_unique
    return f


def main():
    require_frozen()
    registration()
    internal_contract()
    grid=grids("all").reset_index(drop=True)
    old=pd.read_parquet(ROOT/"split_registry.parquet").set_index("grid_id")
    assert grid.set_index("grid_id").space_reserved.equals(old.reindex(grid.grid_id).space_reserved)
    result=extract(grid,fixed_ranks(climate(grid)))
    # The discovery overlap is a bridge test: preserve the accepted event rule.
    earlier=pd.read_parquet(ROOT/"runs/discovery/tables/hydro_events.parquet",
                            columns=["hydro_event_id","year","status","drought_type","stop_idx"])
    earlier=earlier[earlier.year.between(2004,2013)&earlier.status.eq("accepted")]
    now=result[~result.space_reserved&result.year.between(2004,2013)&result.status.eq("accepted")]
    # An otherwise identical exceptionally long dry spell can close beyond the
    # discovery calendar; use only episodes closed within the discovery horizon.
    now=now[now.stop_idx<(2015-1981)*73]
    cols=["hydro_event_id","drought_type","stop_idx"]
    assert earlier[cols].sort_values("hydro_event_id").reset_index(drop=True).equals(
        now[cols].sort_values("hydro_event_id").reset_index(drop=True))
    parquet_atomic(result,RUN/"tables"/"hydro_event_ledger.parquet")
    json_atomic(RUN/"hydro_ready.json",{"accepted_bridge_matches":len(now),
      "candidate_records":len(result),"dataset_version_sha256":sha(META/"dataset_version.json"),
      "status":"PASS","hydro_calendar":[1981,2020]})
    print("CONFIRMATION_HYDRO_COMPLETE",len(result),"BRIDGE",len(now),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--register-only",action="store_true")
    if parser.parse_args().register_only:
        require_frozen();registration()
    else:
        main()
