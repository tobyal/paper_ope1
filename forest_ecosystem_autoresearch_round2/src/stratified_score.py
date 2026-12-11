"""Score opened common-support predictions by preregistered ecology and hydrology strata."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .common import EMBARGO, ROOT, provenance, save_json
from .common_transfer import LEADS, RESULT, ROLES, TARGETS, concat_pair
from .hydro import START, V1, WIDTH
from .sequence_data import historical_eco
from .sequence_models import Data, capped_stratified

OUT = ROOT / "runs/F_stratified"
SOURCE = V1 / "events/definition_crosswalk.parquet"
SIMPLE = {"seasonal", "persistence", "ridge"}


def thresholds(x, quantiles):
    finite = x[np.isfinite(x)]
    return np.quantile(finite, quantiles) if len(finite) else np.full(len(quantiles), np.nan)


def classify(x, cut):
    return np.where(np.isfinite(x), 1 + np.searchsorted(cut, x, side="right"), 0)


def exposure_support(data):
    cols = ["grid_id", "year", "drought_type_r01", "dry_idx", "stop_idx_r01",
            "dry_pentads", "speed_pp_per_pentad"]
    source = pd.read_parquet(SOURCE, columns=cols)
    source = source[source.year.between(2003, 2020) & source.drought_type_r01.isin(["FD", "SD"])]
    source = source.dropna(subset=["dry_idx", "stop_idx_r01"]).copy()
    sites = pd.Index(data.grid.grid_id).get_indexer(source.grid_id)
    assert (sites >= 0).all()
    first = source.dry_idx.to_numpy(dtype=np.int32)
    last = source.stop_idx_r01.to_numpy(dtype=np.int32)
    assert (last > first).all()
    assert first.min()>=0 and last.max()<len(START)
    rank = np.load(V1 / "ranks/rootzone_1981_2002.npy", mmap_mode="r")
    rank = rank.reshape(len(data.grid), -1)
    dose = np.full(len(source), np.nan, np.float32)
    for j in range(0, len(source), 4096):
        ix = slice(j, j + 4096)
        i0, i1 = first[ix], last[ix]
        offset = np.arange(np.max(i1 - i0))
        pos = i0[:, None] + offset
        in_episode = pos < i1[:, None]
        pos = np.minimum(pos, len(START)-1)
        pixels = rank[sites[ix, None], pos]
        total = np.where(in_episode, np.maximum(20-pixels, 0)*WIDTH[pos], 0).sum(axis=1)
        dose[ix] = total
    shape = len(data.cal), len(data.grid)
    kind = np.zeros(shape, np.uint8)
    duration = np.zeros(shape, np.uint8)
    speed_out = np.full(shape, np.nan, np.float32)
    dose_out = np.full(shape, np.nan, np.float32)
    overlap = np.zeros(shape, np.uint8)
    # Project only the actual low-water support; half-open intervals and
    # integer overlap days resolve a composite containing two events.
    starts = data.cal[:, 0]
    ends = data.cal[:, 1:3].max(axis=1)
    begin, end = START[first], START[last]
    a = np.searchsorted(ends, begin, side="right")
    b = np.searchsorted(starts, end, side="left")
    phase = source.drought_type_r01.map({"FD":1, "SD":2}).to_numpy(np.uint8)
    durations = np.where(source.dry_pentads.to_numpy() <= 3, 1, 2)
    rates = source.speed_pp_per_pentad.to_numpy()
    for offset in range(int(np.max(np.maximum(b-a, 0)))):
        possible = a+offset < b
        t = a[possible] + offset
        g = sites[possible]
        days = np.maximum(0, np.minimum(ends[t], end[possible]) - np.maximum(starts[t], begin[possible]))
        # Multiple edges in a composite are rare but counted and resolved
        # deterministically by maximum overlap, then earliest active event.
        keep = np.flatnonzero(possible)
        for i,j in enumerate(keep):
            time,site = t[i],g[i]
            if days[i] > overlap[time,site]:
                overlap[time,site] = days[i]
                kind[time,site] = phase[j]
                duration[time,site] = durations[j]
                speed_out[time,site] = rates[j]
                dose_out[time,site] = dose[j]
    accepted = ~data.grid.space_reserved.to_numpy()[sites] & source.year.between(2006, 2012).to_numpy()
    speed_cut = thresholds(rates[accepted], (.25, .5, .75))
    dose_cut = thresholds(dose[accepted], (.25, .5, .75))
    return kind, duration, speed_out, dose_out, speed_cut, dose_cut


def paired_interval_by_grid(errors, denominator, baseline, grid, block):
    ok = denominator > 0
    ngrid = int(ok.sum())
    labels = grid[f"block_{block}"].to_numpy()[ok]
    codes, names = pd.factorize(labels)
    num = len(names)
    mae = errors[ok] / denominator[ok]
    base = baseline[ok] / denominator[ok]
    paired = mae-base
    difference = paired.mean() if ngrid else np.nan
    if ngrid < 100 or num < 10:
        return ngrid,num,difference,np.nan,np.nan
    influence = np.bincount(codes, weights=paired-difference)
    se = np.sqrt(num/(num-1)*np.sum(influence**2))/ngrid
    return ngrid,num,difference,difference-1.96*se,difference+1.96*se


def training_tail(data):
    ids=capped_stratified(data.train,data.grid,data.cal,120000,np.random.default_rng(42))
    assert not set(data.cal[ids[:,0],3])&EMBARGO
    assert not data.grid.space_reserved.iloc[ids[:,1]].any()
    t,j=ids.T
    tl=t[:,None]+np.asarray(LEADS)[None,:]-1
    y=np.asarray(data.y[tl,j[:,None]])-data.season[tl]
    full=concat_pair(y)
    return np.asarray([[thresholds(np.abs(full[:,h,k]), (.9,))[0] for k in range(6)] for h in range(3)])


def strongest(task):
    table=pd.read_csv(RESULT/task/"tabular/dev_time_2/metrics.csv")
    table=table[table.region.eq("all") & table.weighting.eq("equal_grid") & table.model.isin(SIMPLE)]
    ordered=table.sort_values(["lead","target","mae","model"])
    return ordered.drop_duplicates(["lead","target"]).set_index(["lead","target"]).model.to_dict()


def by_origin_history(data,t,j):
    missing=[]
    for k in range(0,len(t),16384):
        sl = slice(k,k+16384)
        _,valid,_ = historical_eco(data.y,data.cal,t[sl],j[sl],np.arange(24,0,-1))
        missing.append(valid.mean(axis=1))
    z=np.concatenate(missing)
    return np.column_stack((z,np.minimum(z[:,:2],z[:,2:])))


def year_scores(task, role, year, grid, data, simple, cut, support):
    neural=RESULT/task/"neural"/role/f"year_{year}.npz"
    tabular=RESULT/task/"tabular"/role/f"year_{year}.npz"
    kind,duration,speed,dose,speed_cut,dose_cut=support
    with np.load(tabular,allow_pickle=False) as a,np.load(neural,allow_pickle=False) as b:
        pts=a["origins"]
        np.testing.assert_array_equal(pts,b["origins"])
        np.testing.assert_array_equal(a["truth"],b["truth"])
        truth=concat_pair(a["truth"])
        pred={k:concat_pair(z[k]) for z in (a,b) for k in z.files if k not in ("origins","truth")}
    t,j=pts.T
    past=by_origin_history(data,t,j)
    records=[]
    ngrid=len(grid)
    for hi,lead in enumerate(LEADS):
        h=t+lead-1
        weather_dimensions=[
            ("calendar_quarter",np.minimum(4,1+(h%46)//12),("unused","Q1","Q2","Q3","Q4")),
            ("drought_type",kind[h,j],("outside_accepted","FD","SD")),
            ("dry_duration",duration[h,j],("outside_accepted","up_to_3_pentads","over_3_pentads")),
            ("speed_train_quartiles",classify(speed[h,j],speed_cut),("unsupported","Q1","Q2","Q3","Q4")),
            ("dose_train_quartiles",classify(dose[h,j],dose_cut),("unsupported","Q1","Q2","Q3","Q4")),
        ]
        for ti,target in enumerate(TARGETS):
            ok=np.isfinite(truth[:,hi,ti])
            wj=j[ok]
            y=truth[ok,hi,ti]
            baseline=simple[(lead,target)]
            p={k:np.abs(v[ok,hi,ti]-y).astype(np.float64) for k,v in pred.items()}
            dims=weather_dimensions+[
                ("observed_anomaly_train_decile",np.abs(truth[:,hi,ti])>=cut[hi,ti],("main_90p","absolute_tail_10p")),
                ("prior_ecology_coverage",np.digitize(past[:,ti], [.001,.25,.75]),("absent","low","partial","high")),
                ("annual",np.zeros(len(pts),np.uint8),("all",))
            ]
            for dimension,category,labels in dims:
                group=category[ok].astype(np.int64)*ngrid+wj
                width=len(labels)*ngrid
                counts=np.bincount(group,minlength=width).reshape(-1,ngrid)
                base=np.bincount(group,weights=p[baseline],minlength=width).reshape(-1,ngrid)
                for name,err in p.items():
                    ae=np.bincount(group,weights=err,minlength=width).reshape(-1,ngrid)
                    sq=np.bincount(group,weights=err**2,minlength=width).reshape(-1,ngrid)
                    for ix,label in enumerate(labels):
                        count=counts[ix]
                        if not count.sum():
                            continue
                        choose=count>0
                        bmae=float(np.mean(base[ix,choose]/count[choose]))
                        mae=float(np.mean(ae[ix,choose]/count[choose]))
                        row={"task":task,"role":role,"year":year,"lead":lead,"target":target,
                             "model":name,"development_selected_simple":baseline,"dimension":dimension,
                             "stratum":label,"n":int(count.sum()),"mae":mae,"rmse":float(np.sqrt(
                                 np.mean(sq[ix,choose]/count[choose]))),
                             "mae_simple":bmae,"skill_vs_simple":1-mae/bmae if bmae>0 else np.nan}
                        for sz in (2,4):
                            n,nblocks,d,l,u=paired_interval_by_grid(ae[ix], count, base[ix], grid, sz)
                            row.update({"grids":n,f"blocks_{sz}":nblocks,"delta_mae":d,
                                        f"delta_low_{sz}":l,f"delta_high_{sz}":u})
                        records.append(row)
    return pd.DataFrame(records)


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--task",required=True,choices=("T2","T3"))
    cli.add_argument("--roles",nargs="+",choices=tuple(ROLES),default=list(ROLES))
    args=cli.parse_args()
    dest=OUT/args.task
    dest.mkdir(exist_ok=True,parents=True)
    data=Data(args.task,24,8,"dev_time_2",42)
    simple=strongest(args.task)
    support=exposure_support(data)
    cut=training_tail(data)
    for role in args.roles:
        a,b,*_=ROLES[role]
        for year in range(a,b+1):
            assert year not in EMBARGO
            output=dest/f"{role}_{year}.csv"
            if output.is_file():
                continue
            available=[RESULT/args.task/family/role/f"year_{year}.npz" for family in ("tabular","neural")]
            if not all(p.is_file() for p in available):
                continue
            score=year_scores(args.task,role,year,data.grid,data,simple,cut,support)
            p=output.with_suffix(".tmp")
            score.to_csv(p,index=False)
            p.replace(output)
            print("F_ECO_STRATIFIED",args.task,role,year,len(score),flush=True)
    expected={(r,y) for r in args.roles for y in range(ROLES[r][0],ROLES[r][1]+1)}
    if all((dest/f"{r}_{y}.csv").is_file() for r,y in expected) and len(args.roles)==len(ROLES):
        save_json(dest/"receipt.json",{"status":"PASS","years_and_roles":len(expected),
            "tail_train_thresholds":cut.tolist(),"drought_speed_train_quartiles":support[-2].tolist(),
            "drought_dose_train_quartiles":support[-1].tolist(),
            "support":"Identical native target arrays and origins checked for both model families.",
            "intervals":"Paired absolute error vs development-selected strongest legal simple baseline, equal grid, 2 and 4 degree clusters.",
            "sealed_years_read":False,"provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    main()
