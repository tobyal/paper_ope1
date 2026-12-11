"""Background-stratified hydro comparison and source-definition check."""
from pathlib import Path

import numpy as np
import pandas as pd

from .common import BASE, PRIOR, ROOT, cvp_year, day, provenance, read_json, save_json, split_registry
from .hydro import END, START, V1

DEST=ROOT/"runs/A06/background_standardized"
DETAILS=ROOT/"runs/A01/paper_differences"

# Method statements are paraphrased from the published relevant sections;
# any implementation detail absent in the article is left as ambiguous.
AUDIT=[
    ("rootzone","VERIFIED","ERA5-Land 0–1 m thickness-weighted","0–7/7–28/28–100 cm, weights 0.07/0.21/0.72","2.1"),
    ("pentads","VERIFIED","Same-season pentad means ranked against a same-pentad reference","Exact native calendar grouping with source-day checks","2.3"),
    ("reference_years","DIFFERENT","1990–2024 climatology and assessment period","Fixed 1981–2002 and historical 1990–2020; comparison 1991–2020","2.3 and 3.1"),
    ("onset","VERIFIED","Transition from >40th percentile to the 20th","Prior wet anchor beyond 40 and first entry at or below 20","2.3"),
    ("crossing_ties","AMBIGUOUS","No precision/tie convention stated","Frozen threshold uses <=20","2.3"),
    ("rate_end","VERIFIED","40th percentile to first minimum; threshold five percentile points per pentad","First local minimum and explicit clock span as in audited R01","2.3"),
    ("first_vs_global","VERIFIED","First minimum for type and recovery clock","First and global minima retained separately in newly derived ledgers","2.3"),
    ("recovery_threshold","AMBIGUOUS","Recovery to the 20th percentile is described; exact equality and termination-day counting unspecified","First subsequent value >20; calendar excludes the observed recovery pentad as a drought interval","2.3"),
    ("minimum_length","VERIFIED","A minimum event length of four pentads","Minimum four from onset to recovery boundary; stricter variant kept separate","2.3"),
    ("maximum_intensification","AMBIGUOUS","No cap described in the definition section","R01 has no additional cap; alternative segmentation runs separately","2.3"),
    ("calendar_boundaries","AMBIGUOUS","Cross-year and boundary handling unspecified","R01 native calendar continuity and terminal-censoring explicit","2.3"),
    ("missing_events","AMBIGUOUS","Missing-data interruption and censoring rules unspecified","Unknown and unsupported candidates preserved; no silent zero","2.3"),
    ("mpdd","VERIFIED","Monthly ratio of drought days to total days","Exact monthly overlap of open drought window, no double count by forest label","2.4"),
    ("forest_and_regions","DIFFERENT","Paper extent, forest composition, and climate-regional strata","Seven registered reporting regions, legitimate area weighting and co-grid equality","2.2 and 3.1"),
    ("training_information","DIFFERENT","Original feature sources and random pixel split","Round 2 exclusions and grouped development/transfer tests","2.4"),
]


def audit_paper():
    DETAILS.mkdir(parents=True,exist_ok=True)
    a=pd.DataFrame(AUDIT,columns=["method_step","comparison","source_summary","round2_contract","section"])
    a["primary_source"]="https://www.sciopen.com/article/10.1016/j.fecs.2026.100462"
    a.to_csv(DETAILS/"method_comparability.csv",index=False)
    files=["tables/adapted_replication_base_comparison.csv","tables/hydro_forest_dominance_comparison.csv",
           "runs/P0/independent_20_source_recomputations/receipt.json",
           "data_derived/V1_HYDRO/events_compiled/compiled_validation.json"]
    p=read_json(ROOT/files[2])
    assert p["status"]=="PASS" and p["rows"]>=20
    assert all((ROOT/f).is_file() for f in files)
    save_json(DETAILS/"receipt.json",{"status":"PASS","rows":len(a),
       "source":"Yang, Duan and Song (2026), publisher text, §§2.2–2.4 and 3.1",
       "exact_original_processing":"inapplicable where original censoring/day convention is not documented",
       "checks":files,"independent_real_event_checks":p["rows"],"provenance":provenance([Path(__file__)])})


def standardize():
    grid=split_registry()
    ids=pd.Index(grid.grid_id)
    attr=pd.concat([pd.read_parquet(p,columns=["grid_id","forest_map_year","natural_eligible","planted_eligible",
        "natural_share_of_mapped_forest","planted_share_of_mapped_forest"])
        for p in sorted((BASE/"forest_grid_attributes").rglob("*.parquet"))],ignore_index=True)
    archive=[]
    for year in range(1981,1991):
        f=pd.read_parquet(V1/f"year={year}"/"pentads.parquet",columns=["grid_id","days","rootzone","precipitation_mm"])
        f["water_day"]=f.rootzone*f.days
        out=f.groupby("grid_id",sort=False).agg(water=("water_day","sum"),rain=("precipitation_mm","sum"),
               days=("days","sum"),water_p=("rootzone","count"),rain_p=("precipitation_mm","count")).reindex(ids)
        archive.append(out)
    q=np.stack([x.to_numpy() for x in archive])
    only=(q[:,:,3:]==73).all(axis=(0,2))
    water=q[:,:,0].sum(axis=0)/q[:,:,2].sum(axis=0)
    rain=q[:,:,1].mean(axis=0)
    bg=grid[["grid_id","region"]].copy()
    bg["water"]=np.where(only,water,np.nan);bg["rain"]=np.where(only,rain,np.nan)
    for key in ("water","rain"):
        bg[key+"_third"]=bg.groupby("region",observed=True)[key].transform(lambda x:pd.qcut(x,3,labels=False,duplicates="drop"))
    ledger=pd.read_parquet(PRIOR/"runs/completion_r03/tables/hydro_events_fixed.parquet",
         columns=["grid_id","status","drought_type","onset_idx","stop_idx","duration_days","hydro_recovery_days"])
    ledger=ledger[ledger.status.eq("accepted")]
    ledger=ledger.assign(grid_idx=ids.get_indexer(ledger.grid_id))
    ranks=np.load(V1/"ranks/rootzone_1981_2002.npy",mmap_mode="r")
    rows=[]
    for year in range(1991,2021):
        a=attr[attr.forest_map_year.eq(cvp_year(year))].set_index("grid_id").reindex(ids)
        lo=int(day(f"{year}-01-01")); hi=int(day(f"{year+1}-01-01"))
        valid=np.isfinite(ranks[:,year-1981,:]).all(axis=1)&only
        e=ledger[(START[ledger.onset_idx]<hi)&(START[ledger.stop_idx]>lo)]
        for kind in ("FD","SD"):
            q=e[e.drought_type.eq(kind)]
            x0=START[q.onset_idx];x1=START[q.stop_idx]
            n=np.bincount(q.grid_idx,(x0>=lo),minlength=len(grid))
            dd=np.bincount(q.grid_idx,np.maximum(0,np.minimum(x1,hi)-np.maximum(x0,lo)),minlength=len(grid))
            dur=np.bincount(q.grid_idx,np.where(x0>=lo,q.duration_days,0),minlength=len(grid))
            rec=np.bincount(q.grid_idx,np.where(x0>=lo,q.hydro_recovery_days,0),minlength=len(grid))
            for forest in ("natural","planted"):
                for dominance in (.7,.8):
                    idx=valid & a[forest+"_eligible"].eq(True).to_numpy() & a[forest+"_share_of_mapped_forest"].ge(dominance).to_numpy()
                    tab=bg.loc[idx,["region","water_third","rain_third"]].copy()
                    if tab.empty:
                        continue
                    tab["n_events"]=n[idx];tab["drought_days"]=dd[idx];tab["dur_days"]=dur[idx];tab["rewet_days"]=rec[idx];tab["grid_n"]=1
                    tab=tab.groupby(["region","water_third","rain_third"],observed=True).sum(numeric_only=True).reset_index()
                    tab["mpdd_pct"]=100*tab.drought_days/(tab.grid_n*(hi-lo))
                    tab["frequency_per_5yr"]=5*tab.n_events/tab.grid_n
                    tab["duration_days"]=tab.dur_days/tab.n_events.replace(0,np.nan)
                    tab["recovery_days"]=tab.rewet_days/tab.n_events.replace(0,np.nan)
                    rows.append(tab.assign(year=year,drought_type=kind,forest_type=forest,dominance=dominance))
    dest=DEST
    dest.mkdir(parents=True,exist_ok=True)
    cells=pd.concat(rows,ignore_index=True)
    cells.to_csv(dest/"background_strata.csv",index=False)
    index=["year","region","water_third","rain_third","drought_type","dominance"]
    m=cells.pivot(index=index,columns="forest_type",values=["grid_n","mpdd_pct","frequency_per_5yr","duration_days","recovery_days"])
    outcomes=[]
    for estimates,values in m.groupby(level=["drought_type","dominance"]):
        for name in ["mpdd_pct","frequency_per_5yr","duration_days","recovery_days"]:
            use=values[values[name].notna().all(axis=1)]
            w=use["grid_n"].min(axis=1)
            d=use[name].planted-use[name].natural
            outcomes.append({"drought_type":estimates[0],"dominance":estimates[1],"metric":name,"common_cells":len(use),
                            "sum_minimum_grid_years":int(w.sum()),"PF_minus_NF":np.average(d,weights=w) if len(use) else np.nan})
    pd.DataFrame(outcomes).to_csv(dest/"standardized_effects.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(outcomes),"strata":len(cells),
                                    "background":"Pre-period 1981–1990 mean root-zone water and annual precipitation thirds within seven regions. Equal grid counts within strata; overlap is the smaller count.",
                                    "provenance":provenance([Path(__file__)])})
    print("A06_BACKGROUND_STANDARDIZED",len(outcomes),len(cells),flush=True)


if __name__=="__main__":
    audit_paper()
    standardize()
