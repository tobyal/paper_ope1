"""Independent event segmentation and depth/compound-exposure comparisons."""
import argparse
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

from .common import CFG, PRIOR, ROOT, day, parquet_atomic, provenance, read_json, save_json, split_registry, verify_frozen
from .hydro import END, START, V1, WIDTH, YEARS

TABLE=ROOT/"tables"
R03=PRIOR/"runs/completion_r03/tables"
R04=PRIOR/"runs/extension_r04/tables"


def block_receipt(code,sub,**items):
    save_json(ROOT/f"runs/{code}/{sub}/receipt.json",{"status":"PASS",
      "provenance":provenance([Path(__file__)]),**items})


def intervals(mask):
    return zip(*[iter(np.flatnonzero(np.diff(mask,prepend=False,append=False)))]*2)


def identify(p,style):
    """Return disjoint finite episode supports and unclassified candidates.

    The alternative splits at sustained rewetting, so a single wet pentad
    inside the event is bridged. Early recovery and unknown source support
    remain explicit states, rather than being treated as no drought.
    """
    good=np.isfinite(p)
    low=good&(p<=20)
    above=good&(p>40)
    anchor=np.flatnonzero(above|~good)
    i=0
    while i<len(p):
        remaining=np.flatnonzero(low[i:])
        if not len(remaining):
            break
        first=i+remaining[0]
        n=anchor.searchsorted(first)-1
        start=int(anchor[n]) if n>=0 and anchor[n]>=i and good[anchor[n]] else -1
        t=first
        while t<len(p):
            if not good[t]:
                break
            if not low[t]:
                if style=="primary" or (t+1<len(p) and good[t+1] and not low[t+1]):
                    break
            t+=1
        if t==len(p):
            reason="right_censored"
        elif not good[t]:
            reason="missing_recovery_support"
        elif start<0:
            reason="unanchored"
        elif t-start<4:
            reason="too_short"
        else:
            reason="accepted"
        values=p[first:t]
        ascending=np.flatnonzero(np.diff(values)>0)
        m=int(ascending[0]) if len(ascending) else len(values)-1
        while m>0 and values[m-1]==values[m]:
            m-=1
        first_min=first+m
        absolute=first+int(np.argmin(values))
        speed=(40-float(p[first_min]))/(first_min-start) if start>=0 else np.nan
        rate=(float(p[start])-float(p[first]))/(first-start) if start>=0 else np.nan
        if style=="primary":
            dtype="FD" if speed>=5 else "SD" if start>=0 else "unknown"
        else:
            sustained=start>=0 and np.all(np.diff(p[start:first+1])<0)
            fast=sustained and first-start<=5 and rate>=10
            dtype="FD" if fast and 6<=t-start<=18 else "SD" if start>=0 and not fast else "unknown"
            if fast and not 6<=t-start<=18 and reason=="accepted":
                reason="outside_alt_fast_duration"
        yield start,first,first_min,absolute,t,reason,dtype,speed,rate
        # A >40 recovery bin may itself anchor the next episode.
        i=t if t>first else first+1


def build_ledger(layer,style,grid,percentiles,path):
    if path.exists() and path.with_suffix(".json").exists():
        return pd.read_parquet(path)
    rows=[]
    for g,series in zip(grid.itertuples(index=False),percentiles):
        for s,c,m,a,t,status,kind,speed,rate in identify(series,style):
            y=1981+(s if s>=0 else c)//73
            if y<1991:
                continue
            end=int(END[t-1])
            x=np.diff(series[s:m+1]) if s>=0 else np.array([])
            dose=float(np.dot(np.maximum(20-series[c:t],0),WIDTH[c:t]))
            rows.append((f"{g.grid_id}:{START[c]}",g.grid_id,g.region,g.block_2,y,s,c,m,a,t,status,kind,speed,rate,
                         (START[c]-START[s]) if s>=0 else np.nan,
                         (end-START[s]) if s>=0 else np.nan,
                         int(np.sum(series[c:t]<=20)),float(series[m]),float(series[a]),dose,
                         float(np.max(-x)) if len(x) else np.nan))
    names=["hydro_event_id","grid_id","region","block_2","year","onset_idx","dry_idx","first_minimum_idx",
           "absolute_minimum_idx","stop_idx","status","drought_type","speed_pp_pentad","cross_speed_pp_pentad",
           "formation_days","duration_days","dry_pentads","first_minimum_pct","absolute_minimum_pct",
           "deficit_pct_days","maximum_single_drop_pp"]
    f=pd.DataFrame.from_records(rows,columns=names);f["depth"]=layer;f["definition"]=style
    assert f.hydro_event_id.is_unique
    a=f[f.status.eq("accepted")].sort_values(["grid_id","onset_idx"])
    b=a.groupby("grid_id").stop_idx.shift()
    assert (b.isna()|b.le(a.onset_idx)).all()
    parquet_atomic(f,path)
    save_json(path.with_suffix(".json"),{"rows":len(f),"depth":layer,"definition":style,
       "accepted":int(f.status.eq("accepted").sum()),"status":"PASS"})
    print("R2_LEDGER_COMPLETE",layer,style,len(f),int(f.status.eq("accepted").sum()),flush=True)
    return f


def exposure_summary(grid):
    """National and regional paper-facing comparison, plus dominance control."""
    old=pd.read_csv(R03/"hydro_exposure_summary.csv")
    points=old[old.period.eq("1991–2020")].copy()
    assert points.reference.nunique()==2 and set(grid.region).issubset(points.region)
    points.to_csv(TABLE/"adapted_replication_base_comparison.csv",index=False)
    source=pd.read_parquet(R03/"hydro_events_fixed.parquet",
         columns=["grid_id","year","status","drought_type","onset_idx","stop_idx","duration_days","hydro_recovery_days"])
    accepted=source[source.status.eq("accepted")]
    f=pd.read_parquet(V1/"year=2003/pentads.parquet",columns=["grid_id","rootzone_percentile_fixed"])
    assert len(f)==len(grid)*73
    # Cohort rules operate on frozen area, before inspecting exposures.
    from .common import BASE,cvp_year
    attrs=pd.concat([pd.read_parquet(p,columns=["grid_id","forest_map_year","natural_eligible","planted_eligible",
          "natural_share_of_mapped_forest","planted_share_of_mapped_forest","natural_mapped_area","planted_mapped_area"])
                     for p in sorted((BASE/"forest_grid_attributes").rglob("*.parquet"))],ignore_index=True)
    assert not attrs.duplicated(["grid_id","forest_map_year"]).any()
    index=pd.Index(grid.grid_id)
    rank=np.load(V1/"ranks/rootzone_1981_2002.npy",mmap_mode="r")
    seg=np.isfinite(rank).all(axis=2)
    rows=[]
    for year in range(1991,2021):
        lo=int(day(f"{year}-01-01"));hi=int(day(f"{year+1}-01-01"));yi=year-1981
        f=attrs[attrs.forest_map_year.eq(cvp_year(year))].set_index("grid_id").reindex(grid.grid_id)
        nat=f.natural_eligible.to_numpy(bool);pl=f.planted_eligible.to_numpy(bool)
        e=accepted[(accepted.onset_idx<(yi+1)*73)&(accepted.stop_idx>yi*73)]
        for typ,d in e.groupby("drought_type"):
            jj=index.get_indexer(d.grid_id);assert (jj>=0).all()
            a=START[d.onset_idx];b=END[d.stop_idx-1];start=a>=lo
            counts=np.bincount(jj,start,minlength=len(grid))
            dose=np.bincount(jj,np.maximum(0,np.minimum(b,hi)-np.maximum(a,lo)),minlength=len(grid))
            dur=np.bincount(jj,np.where(start,d.duration_days,0),minlength=len(grid))
            rec=np.bincount(jj,np.where(start,d.hydro_recovery_days,0),minlength=len(grid))
            for forest,basic in [("natural",nat),("planted",pl)]:
                area=f[forest+"_mapped_area"].to_numpy()
                for scope in ("eligible_equal","eligible_area","both_equal","dominant_70","dominant_80"):
                    m=basic&seg[:,yi]
                    if scope=="both_equal":m&=nat&pl
                    if scope.startswith("dominant"):
                        m&=f[forest+"_share_of_mapped_forest"].to_numpy()>=int(scope[-2:])*.01
                    for region in ["national",*sorted(grid.region.unique())]:
                        mask=m if region=="national" else m&grid.region.eq(region).to_numpy()
                        if not mask.any():continue
                        w=area[mask] if scope=="eligible_area" else np.ones(mask.sum())
                        n=float(np.dot(w,counts[mask]))
                        rows.append((year,region,forest,typ,scope,int(mask.sum()),float(w.sum()),n,
                                     float(np.dot(w,dose[mask])),float(w.sum()*(hi-lo)),
                                     float(np.dot(w,dur[mask])),float(np.dot(w,rec[mask]))))
    table=pd.DataFrame(rows,columns=["year","region","forest_type","drought_type","scope",
        "grid_years","weight_sum","onset_weighted","drought_day_weighted","calendar_day_weighted",
        "duration_weighted","recovery_weighted"])
    both=table[table.scope.eq("both_equal")]
    eq=both.pivot(index=["year","region","drought_type"],columns="forest_type",values=[
        "grid_years","onset_weighted","drought_day_weighted","calendar_day_weighted"])
    for k in eq.columns.levels[0]:
        assert np.array_equal(eq[k].natural,eq[k].planted,equal_nan=True)
    table["MPDD_pct"]=100*table.drought_day_weighted/table.calendar_day_weighted
    table["days_per_event"]=table.duration_weighted/table.onset_weighted.replace(0,np.nan)
    table["recovery_days_per_event"]=table.recovery_weighted/table.onset_weighted.replace(0,np.nan)
    table["frequency_per_5_years"]=5*table.onset_weighted/table.weight_sum
    table.to_csv(TABLE/"hydro_forest_dominance_comparison.csv",index=False)
    # Standardize dominance contrast over year, geographic region and historical
    # water background. Cohort remains adaptive/observational, not causal.
    # Historical physical water is used for downstream matching. Here avoid
    # interpreting similarly ranked percentiles as a physical climate gradient.
    index_weighted=table[table.scope.isin(["dominant_70","dominant_80"])&table.region.ne("national")]
    b=index_weighted.pivot(index=["year","region","drought_type","scope"],columns="forest_type",
       values=["grid_years","MPDD_pct","frequency_per_5_years"]).dropna()
    std=[]
    for (typ,scope),f in b.groupby(level=["drought_type","scope"]):
        w=np.minimum(f["grid_years"].natural,f["grid_years"].planted)
        for m in ["MPDD_pct","frequency_per_5_years"]:
            std.append((typ,scope,m,len(f),float(w.sum()),float(np.average(f[m].planted-f[m].natural,weights=w))))
    pd.DataFrame(std,columns=["drought_type","scope","metric","year_region_strata","overlap_grid_years",
                           "pf_minus_nf"]).to_csv(TABLE/"hydro_standardized_year_region.csv",index=False)
    for sub in ("dual_grid","dominant_80_70","area_weight"):
        block_receipt("A06",sub,rows=len(table),output="tables/hydro_forest_dominance_comparison.csv")
    # The background-water extension of A06 is deliberately still PENDING.
    for sub in ("primary_and_historical_reference","national_regions"):
        block_receipt("A01",sub,rows=len(points),output="tables/adapted_replication_base_comparison.csv",
                     note="Verified Round1 baseline with newly computed full dominance and co-location table.")


def compound(grid):
    root=np.load(V1/"ranks/rootzone_1981_2002.npy",mmap_mode="r")
    rain=np.load(V1/"ranks/precipitation_mm_1981_2002.npy",mmap_mode="r")
    effects={"soil_vpd":(root,"vpd_kpa"),"soil_heat":(root,"temperature_c"),
             "rain_vpd":(rain,"vpd_kpa")}
    rows=[]
    for name,(moisture,other) in effects.items():
        vap=np.load(V1/f"ranks/{other}_1981_2002.npy",mmap_mode="r")
        for cutoff in (80,90):
            for yi in range(10,40):
                yr=1981+yi
                offset=yi*73
                grouping=pd.DatetimeIndex(START[offset:offset+73].astype("datetime64[D]")).quarter.to_numpy()
                finite=np.isfinite(moisture[:,yi])&np.isfinite(vap[:,yi])
                flags=np.where(finite,(moisture[:,yi]<=20).astype(np.int8)+2*(vap[:,yi]>=cutoff),-1)
                for region in ["national",*sorted(grid.region.unique())]:
                    mask=np.ones(len(grid),bool) if region=="national" else grid.region.eq(region).to_numpy()
                    for q in range(1,5):
                        t=grouping==q
                        values=flags[mask][:,t]
                        for state in (-1,0,1,2,3):
                            yes=values==state
                            count=int(yes.sum())
                            runs=int((yes&~np.pad(yes[:,:-1],((0,0),(1,0)))).sum())
                            rows.append((name,cutoff,yr,q,region,state,count,int(yes.any(axis=1).sum()),
                                         int((yes*WIDTH[offset:offset+73][t]).sum()),runs))
    tab=pd.DataFrame(rows,columns=["contrast","upper_percentile","year","quarter","region","state",
                                  "grid_pentads","distinct_grids","grid_days","within_quarter_run_fragments"])
    tab.to_csv(TABLE/"compound_pressure_coverage.csv",index=False)
    for n in ("soil_vpd","soil_heat","rain_vpd","four_quadrants","p80_sensitivity"):
        block_receipt("A04",n,rows=len(tab),output="tables/compound_pressure_coverage.csv")


def main():
    verify_frozen()
    grid=split_registry()
    assert (ROOT/"runs/P2/V1_HYDRO/receipt.json").exists()
    out=V1/"events";out.mkdir(exist_ok=True)
    TABLE.mkdir(exist_ok=True)
    root=np.load(V1/"ranks/rootzone_1981_2002.npy",mmap_mode="r").reshape(len(grid),-1)
    alt=build_ledger("rootzone","independent_two_pentad_recovery",grid,root,out/"rootzone_alternative.parquet")
    for name in ("layer1","layer2","layer3","shallow_0_28cm"):
        p=np.load(V1/f"ranks/{name}_1981_2002.npy",mmap_mode="r").reshape(len(grid),-1)
        path=out/f"{name}_r01.parquet"
        f=build_ledger(name,"primary",grid,p,path)
        block_receipt("A03",name,rows=len(f),dataset=str(path.relative_to(ROOT)))
        del f
    use=["hydro_event_id","grid_id","region","year","status","drought_type","onset_idx","dry_idx","stop_idx",
         "speed_pp_per_pentad","dry_pentads"]
    prior=pd.read_parquet(R03/"hydro_events_fixed.parquet",columns=use)
    strict=pd.read_parquet(R04/"strict_fd_events.parquet",columns=["hydro_event_id"])
    accepted=prior[prior.status.eq("accepted")].copy()
    base=accepted.merge(strict.assign(r04_strict=True),on="hydro_event_id",how="left",validate="one_to_one")
    base["r04_strict"]=base.r04_strict.fillna(False).astype(bool)
    for q in (4,5,6):
        base[f"class_speed_{q}"]=np.where(base.speed_pp_per_pentad>=q,"FD","SD")
    other=alt[alt.status.eq("accepted")][["hydro_event_id","drought_type","onset_idx","stop_idx"]]
    out_diff=base.merge(other,on="hydro_event_id",how="outer",validate="one_to_one",suffixes=("_r01","_alt"),indicator=True)
    out_diff["cross_anchor_same"]=(out_diff._merge=="both")
    parquet_atomic(out_diff,out/"definition_crosswalk.parquet")
    compare=out_diff.groupby(["_merge","drought_type_r01","drought_type_alt","r04_strict"],dropna=False,
                             observed=True).size().rename("events").reset_index()
    compare.to_csv(TABLE/"hydro_definition_comparison.csv",index=False)
    base.groupby(["region","year","r04_strict","class_speed_4","class_speed_5","class_speed_6"]
                 ).size().rename("events").reset_index().to_csv(TABLE/"hydro_speed_and_strict_sensitivity.csv",index=False)
    for name,n in [("r01",len(accepted)),("r04_subset",len(strict)),("independent_segmentation",len(alt)),
                   ("speed_4_5_6",len(base)),("event_overlap_and_migration",len(out_diff))]:
        block_receipt("A02",name,rows=n)
    block_receipt("A03","rootzone",rows=len(prior),source="Round1 reproduced event ledger on frozen rootzone.")
    compound(grid)
    exposure_summary(grid)
    print("A_EVENT_COMPARISONS_DONE",len(accepted),len(strict),len(alt),flush=True)


if __name__=="__main__":
    main()
