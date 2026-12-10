"""Exploratory effect sizes, coverage and clustered resampling."""
import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import ROOT, PROTOCOL, json_atomic
from ecology import VARIANTS, METRICS


def clusters(frame,value,block):
    by_grid = frame.groupby(["grid_id",block],as_index=False)[value].mean()
    sums = by_grid.groupby(block)[value].agg(["sum","size"])
    estimate = by_grid[value].mean()
    interval = [np.nan]*4
    if len(sums)>=10:
        rng = np.random.default_rng(PROTOCOL["seed"])
        ids = rng.integers(0,len(sums),(1500,len(sums)))
        result = sums["sum"].to_numpy()[ids].sum(axis=1)/sums["size"].to_numpy()[ids].sum(axis=1)
        interval = np.quantile(result,[.025,.975,.0125,.9875]).tolist()
    return [len(frame),len(by_grid),len(sums),estimate,*interval]


def comparisons(folder, variant, metric):
    fields=["hydro_event_id","forest_type","metric","dry_anomaly","pre_anomaly","post_anomaly",
            "dry_min_anomaly","dry_observed_gpp_anomaly_kgC_m2","dry_paired_periods",
            "eco_recovery_status","dry_valid_slot_bits","dry_mean_valid_area_fraction"]
    common=["hydro_event_id","grid_id","block_2","block_4","region","drought_type","year",
            "dry_pentads","speed_pp_per_pentad","reference_annual_precip_mm","first_dry_vpd_kpa",
            "preceding_dry_overlaps_pre_window","same_grid_eligible_pair"]
    files=sorted((folder/"ecological_response_events"/f"variant={variant}").glob("*.parquet"))
    raw=pd.concat([pd.read_parquet(p,columns=list(dict.fromkeys(fields+common)),
                       filters=[("metric","=",metric)]) for p in files],ignore_index=True)
    natural=raw[raw.forest_type.eq("natural")]
    planted=raw[raw.forest_type.eq("planted")]
    pair=natural[common+fields[3:]].merge(planted[["hydro_event_id"]+fields[3:]],on="hydro_event_id",
                                        suffixes=("_nf","_pf"),validate="one_to_one")
    assert len(pair)*2==len(raw)
    assert pair.dry_valid_slot_bits_nf.eq(pair.dry_valid_slot_bits_pf).all()
    scale=1000 if metric=="gpp" else 1
    for phase in ("dry","pre","post","dry_min"):
        pair[phase]=(pair[phase+"_anomaly_pf"]-pair[phase+"_anomaly_nf"])*scale
    pair["observed_gpp_total"]=(pair.dry_observed_gpp_anomaly_kgC_m2_pf
                               -pair.dry_observed_gpp_anomaly_kgC_m2_nf)*1000
    pair["dry_minus_pre"]=pair.dry-pair.pre
    pair["dry_post_supported"]=pair.dry.where(pair.post.notna())
    pair["dry_pre_supported"]=pair.dry.where(pair.pre.notna())
    pair["pre_dry_supported"]=pair.pre.where(pair.dry.notna())
    pair["post_dry_supported"]=pair.post.where(pair.dry.notna())
    pair["pre_dry_unexposed"]=pair.pre_dry_supported.where(~pair.preceding_dry_overlaps_pre_window)
    pair["dry_minus_clean_pre"]=pair.dry_minus_pre.where(~pair.preceding_dry_overlaps_pre_window)
    pair["dry_nf"]=pair.dry_anomaly_nf*scale
    pair["dry_pf"]=pair.dry_anomaly_pf*scale
    for variable,edges,names in [
        ("speed_pp_per_pentad",[-np.inf,5,10,20,np.inf],["<5","5–10","10–20","≥20"]),
        ("reference_annual_precip_mm",[-np.inf,600,1000,np.inf],["<600","600–1000","≥1000"]),
        ("first_dry_vpd_kpa",[-np.inf,0.75,1.5,np.inf],["<0.75","0.75–1.5","≥1.5"]),
    ]:
        pair[variable+"_bin"]=pd.cut(pair[variable],edges,labels=names,right=False)
    return pair, raw


def hydro_summary(folder):
    result=[]
    for variant in ("fixed","historical"):
        ann=pd.read_csv(folder/f"hydro_exposure_{variant}.csv")
        month=pd.read_csv(folder/f"hydro_mpdd_{variant}.csv")
        for frame in (ann,month):
            frame["map_period"]=np.where(frame.year<=1995,"1991–1995",
                np.where(frame.year<=2000,"1996–2000",np.where(frame.year<=2005,"2001–2005",
                np.where(frame.year<=2010,"2006–2010","2011–2014"))))
        keys=["region","forest_type","drought_type"]
        for period in ["all",*ann.map_period.unique()]:
            filtered=ann if period=="all" else ann[ann.map_period.eq(period)]
            m=month if period=="all" else month[month.map_period.eq(period)]
            for k,f in filtered.groupby(keys):
                mm=m[(m.region==k[0])&(m.forest_type==k[1])&(m.drought_type==k[2])]
                w=f.onsets.to_numpy()
                def weighted(field):
                    ok=f[field].notna()
                    return np.average(f.loc[ok,field],weights=w[ok]) if w[ok].sum() else np.nan
                counts=f.grid_years.sum()
                result.append((variant,period,*k,counts,w.sum(),5*w.sum()/counts,
                    weighted("mean_duration_days"),weighted("mean_hydro_recovery_days"),
                    mm.mpdd_equal_grid_pct.mean(),mm.mpdd_forest_area_weighted_pct.mean()))
    f=pd.DataFrame(result,columns=["reference","period","region","forest_type","drought_type",
            "grid_years","events_assigned_for_summary","events_per_five_grid_years",
            "duration_days","hydro_recovery_days","mpdd_equal_grid_pct","mpdd_forest_area_weighted_pct"])
    f.to_csv(folder/"hydro_exposure_summary.csv",index=False)
    return f


def figure(effects, table):
    fig, axs = plt.subplots(1,2,figsize=(11,4),layout="constrained")
    for ax,metric in zip(axs,METRICS):
        subset=effects[(effects.metric==metric)&(effects.stratum=="all")&(effects.block=="block_2")&
                       ((effects.endpoint=="dry")|((effects.variant=="median")&
                        effects.endpoint.isin(["pre_dry_supported","dry_minus_pre","post_dry_supported"])))]
        subset=subset[subset.lo95.notna()]
        labels=[f"{r.variant} · {r.endpoint}  ({r.events:,})" for r in subset.itertuples()]
        pos=np.arange(len(subset))
        ax.axvline(0,color="0.5",ls="--",lw=1)
        ax.errorbar(subset.estimate,pos,
                    xerr=np.maximum(0,np.vstack([subset.estimate-subset.lo95,subset.hi95-subset.estimate])),
                    fmt="o",color="#147d7d",capsize=3)
        ax.set_yticks(pos,labels)
        ax.invert_yaxis()
        ax.set_xlabel("PF − NF (EVI units)" if metric=="evi" else "PF − NF (g C m⁻² day⁻¹)")
        ax.set_title(metric.upper())
    fig.suptitle("Discovery paired anomalies · 2°-block bootstrap 95% intervals")
    fig.savefig(table.parent/"figures/paired_effects.png",dpi=180)
    plt.close(fig)


def summarize(stage):
    run=ROOT/"runs"/stage
    table=run/"tables"; assert (table/"ecology_complete.json").exists()
    (run/"figures").mkdir(exist_ok=True)
    hydro_summary(table)
    results=[]; recoveries=[]; supports=[]; agreement=[]
    for variant in VARIANTS:
        pairs={}
        for metric in METRICS:
            p,raw=comparisons(table,variant,metric)
            pairs[metric]=p[["hydro_event_id","dry","dry_valid_slot_bits_nf"]].copy()
            def add(scope,sub,endpoint,block="block_2"):
                f=sub.dropna(subset=[endpoint])
                results.append((variant,metric,scope,endpoint,block,*clusters(f,endpoint,block)))
            for ep in ("dry","dry_nf","dry_pf","pre_dry_supported","dry_pre_supported","dry_minus_pre",
                       "dry_minus_clean_pre","pre_dry_unexposed","post_dry_supported","dry_post_supported",
                       "dry_min","observed_gpp_total"):
                if ep=="observed_gpp_total" and metric!="gpp":
                    continue
                add("all",p,ep)
            add("all",p,"dry","block_4")
            add("at_least_four_dry_pentads",p[p.dry_pentads.ge(4)],"dry")
            for kind in ("FD","SD"):
                add(kind,p[p.drought_type.eq(kind)],"dry")
            if variant=="median":
                for col in ("year","region","speed_pp_per_pentad_bin","reference_annual_precip_mm_bin","first_dry_vpd_kpa_bin"):
                    for key,sub in p.groupby(col,observed=True):
                        add(col+":"+str(key),sub,"dry")
                        if col=="region":
                            add("exclude_region:"+str(key),p[~p.region.eq(key)],"dry")
            for item in p.groupby("region"):
                name,f=item
                supports.append((variant,metric,name,len(f),int(f.same_grid_eligible_pair.sum()),
                    int(f.dry.notna().sum()),int(f.dry_minus_pre.notna().sum()),
                    int(f.post_dry_supported.notna().sum()),int(f.loc[f.dry.notna(),"grid_id"].nunique())))
            r=raw.groupby(["forest_type","eco_recovery_status"],as_index=False).size()
            r["variant"]=variant;r["metric"]=metric
            recoveries.append(r)
        concordance=pairs["evi"].merge(pairs["gpp"],on="hydro_event_id",suffixes=("_evi","_gpp"),
                                       validate="one_to_one").dropna(subset=["dry_evi","dry_gpp"])
        if variant=="joint":
            # Same native cross-metric support does not guarantee both seasonal baselines.
            # Restrict concordance to identical periods in both phase summaries.
            concordance=concordance[concordance.dry_valid_slot_bits_nf_evi.eq(concordance.dry_valid_slot_bits_nf_gpp)]
        nonzero=(concordance.dry_evi.ne(0)&concordance.dry_gpp.ne(0))
        agreement.append((variant,len(concordance),int(nonzero.sum()),
           int((np.sign(concordance.dry_evi)==np.sign(concordance.dry_gpp))[nonzero].sum())))
    cols=["variant","metric","stratum","endpoint","block","events","grids","blocks","estimate",
          "lo95","hi95","lo97_5","hi97_5"]
    effects=pd.DataFrame(results,columns=cols)
    effects["unit"]=np.where(effects.metric.eq("evi"),"EVI unit",
                           np.where(effects.endpoint.eq("observed_gpp_total"),"g C m-2 observed days",
                                    "g C m-2 day-1 composite rate"))
    effects.to_csv(table/"paired_effect_sizes.csv",index=False)
    pd.concat(recoveries,ignore_index=True).to_csv(table/"recovery_proxy_censor_counts.csv",index=False)
    pd.DataFrame(supports,columns=["variant","metric","region","enrolled_unique_events",
        "both_forest_types_eligible","dry_analyzable","pre_dry_analyzable","dry_post_analyzable",
        "dry_distinct_grids"]).to_csv(table/"paired_regional_support.csv",index=False)
    pd.DataFrame(agreement,columns=["variant","both_metric_event_pairs","nonzero_pairs","same_sign_pairs"]).to_csv(
        table/"cross_metric_agreement.csv",index=False)
    figure(effects,table)
    json_atomic(table/"summary_complete.json",{"stage":stage,"effect_rows":len(effects),
                "confirmation_rows_used":0,"bootstrap_replicates":1500})
    print("DISCOVERY_EFFECT_SUMMARY",stage,len(effects),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["pilot","discovery"])
    summarize(parser.parse_args().stage)
