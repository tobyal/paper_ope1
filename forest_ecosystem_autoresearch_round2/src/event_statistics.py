"""Summarize actual event endpoint partitions, retaining common-sample and support contrasts."""
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .common import ROOT, provenance, save_json
from .event_view import RESULT, WINDOWS

DEST=ROOT/"runs/B_EVENT_ENDPOINTS"
V2_RECEIPT=ROOT/"runs/P2/V2_EVENT/receipt.json"


def statistics(p,y,weight=None):
    known=p[y].notna()
    z=p.loc[known,y].to_numpy(dtype=np.float64)
    if not len(z):
        return {"n":0}
    w=np.ones(len(z),np.float64) if weight is None else p.loc[known,weight].to_numpy(dtype=np.float64)
    if w.sum()==0:
        return {"n":0}
    value=np.average(z,weights=w)
    clusters=pd.Series(w*(z-value)).groupby(p.loc[known,"block_2"].to_numpy()).sum()
    b=len(clusters)
    se=float(np.sqrt(np.square(clusters).sum()*b/(b-1))/w.sum()) if b>1 else np.nan
    return {"n":len(z),"grids":p.loc[known,"grid_id"].nunique(),"blocks":b,
            "effect":value,"lower_95":value-1.96*se,"upper_95":value+1.96*se}


def chunks(source):
    ids=["hydro_event_id","grid_id","region","block_2","year","forest_type","metric","drought_type"]
    schema=set(pq.read_schema(source).names)
    assert set(ids)<=schema
    stats=[];focus=[]
    for days in WINDOWS:
        relevant=[c for c in schema if c.startswith((f"dry_{days}_",f"pre_{days}_",f"post_{days}_"))]
        f=pd.read_parquet(source,columns=[*ids,*sorted(relevant)])
        for (kind,metric),q in f.groupby(["drought_type","metric"],sort=False):
            k=["hydro_event_id","grid_id","region","block_2","year"]
            q0=q[q.forest_type.eq("natural")].drop(columns=["forest_type","metric","drought_type"])
            q1=q[q.forest_type.eq("planted")].drop(columns=["forest_type","metric","drought_type"])
            d=q0.merge(q1,on=k,suffixes=("_nf","_pf"),validate="one_to_one")
            for phase in ("pre","dry","post"):
                prefix=f"{phase}_{days}"
                left=d[prefix+"_pair_count_nf"];right=d[prefix+"_pair_count_pf"]
                assert np.array_equal(left,right)
                assert np.array_equal(d[prefix+"_pair_mask_nf"],d[prefix+"_pair_mask_pf"])
                for minobs in (1,2):
                    e=d.loc[left.ge(minobs)].copy()
                    stats.append({"days":days,"phase":phase,"contrast":"support_count","minimum":minobs,
                                  "metric":metric,"dro_type":kind,"n":len(e),"event_denominator":len(d),
                                  "days_observed_avg":e[prefix+"_observed_days_nf"].mean()})
                    for method,cols in {
                        "median":(prefix+"_median_anomaly",prefix+"_median_anomaly"),
                        "mean_on_common_slots":(prefix+"_mean_same",prefix+"_median_on_mean_same"),
                        "harmonic_on_common_slots":(prefix+"_harmonic_same",prefix+"_median_on_harmonic_same"),
                        "lowest":(prefix+"_median_least_anomaly",prefix+"_median_least_anomaly"),
                    }.items():
                        target,reference=cols
                        a=prefix+("_"+method.split("_")[0]+"_same_n" if method.endswith("common_slots") else "_pair_count")
                        subset=e[e[a+"_nf"].ge(minobs)].copy()
                        subset["pair_effect"]=subset[target+"_pf"]-subset[target+"_nf"]
                        subset["reference_effect"]=subset[reference+"_pf"]-subset[reference+"_nf"]
                        subset["difference_from_common_median"]=subset.pair_effect-subset.reference_effect
                        for label in ("pair_effect","reference_effect","difference_from_common_median"):
                            stats.append({"days":days,"phase":phase,"contrast":label,"baseline":method,"minimum":minobs,
                                          "metric":metric,"dro_type":kind,"event_denominator":len(d),**statistics(subset,label)})
                    if metric=="gpp":
                        e["carbon_support_integral"]=e[prefix+"_observed_gpp_integral_pf"]-e[prefix+"_observed_gpp_integral_nf"]
                        stats.append({"days":days,"phase":phase,"unit":"kg C m-2 (observed days)",
                            "contrast":"carbon_support_integral","minimum":minobs,"metric":metric,
                            "dro_type":kind,"event_denominator":len(d),**statistics(e,"carbon_support_integral")})
            for minobs in (1,2):
                pre=f"pre_{days}";dry=f"dry_{days}"
                take=d[pre+"_pair_count_nf"].ge(minobs)&d[dry+"_pair_count_nf"].ge(minobs)
                e=d[take].copy()
                e["dry_minus_pre"]=(e[dry+"_median_anomaly_pf"]-e[dry+"_median_anomaly_nf"])-(
                                    e[pre+"_median_anomaly_pf"]-e[pre+"_median_anomaly_nf"])
                e["standardized_dry_minus_pre"]=(e[dry+"_standardized_pf"]-e[dry+"_standardized_nf"])-(
                                                 e[pre+"_standardized_pf"]-e[pre+"_standardized_nf"])
                stats.append({"days":days,"phase":"dry_minus_pre","contrast":"paired_PF_minus_NF","unit":"EVI" if metric=="evi" else "kg C m-2 day-1",
                              "minimum":minobs,"metric":metric,"dro_type":kind,
                              "event_denominator":len(d),**statistics(e,"dry_minus_pre")})
                if minobs==1:
                    e["dry_bits"]=e[dry+"_pair_mask_nf"]
                    e["pre_bits"]=e[pre+"_pair_mask_nf"]
                    e["metric"]=metric
                    e["event_class"]=kind
                    focus.append(e[[*k,"metric","event_class","standardized_dry_minus_pre","dry_bits","pre_bits"]])
        joined=pd.concat([k for k in focus],ignore_index=True)
        focus=[]
        o=["hydro_event_id","grid_id","region","block_2","year","event_class"]
        a=joined[joined.metric.eq("evi")].drop(columns="metric")
        b=joined[joined.metric.eq("gpp")].drop(columns="metric")
        x=a.merge(b,on=o,how="inner",suffixes=("_evi","_gpp"),validate="one_to_one")
        # Same realized nominal composite IDs for EVI and GPP; original QA
        # supports can nevertheless differ within paired forest pixels.
        x=x[x.dry_bits_evi.eq(x.dry_bits_gpp)&x.pre_bits_evi.eq(x.pre_bits_gpp)]
        x=x.dropna(subset=["standardized_dry_minus_pre_evi","standardized_dry_minus_pre_gpp"]).copy()
        x["gpp_minus_evi_standardized"]=x.standardized_dry_minus_pre_gpp-x.standardized_dry_minus_pre_evi
        x["same_sign"]=np.sign(x.standardized_dry_minus_pre_gpp)==np.sign(x.standardized_dry_minus_pre_evi)
        for kind,e in x.groupby("event_class"):
            stats.append({"days":days,"phase":"dry_minus_pre","contrast":"gpp_minus_evi_standardized",
                          "unit":"metric-specific robust standard deviations","minimum":1,"metric":"both",
                          "dro_type":kind,**statistics(e,"gpp_minus_evi_standardized")})
            stats.append({"days":days,"phase":"dry_minus_pre","contrast":"gpp_evi_direction_agreement",
                          "unit":"proportion","minimum":1,"metric":"both","dro_type":kind,**statistics(e,"same_sign")})
    return pd.DataFrame(stats)


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    while True:
        for path in sorted(RESULT.glob("definition=*/year=*/events.parquet")):
            if not (path.parent/"receipt.json").exists():
                continue
            definition=path.parent.parent.name.split("=")[-1]
            yr=int(path.parent.name.split("=")[-1])
            out=DEST/f"{definition}_{yr}.csv"
            if out.exists():
                continue
            statistics_table=chunks(path)
            assert len(statistics_table)>0
            statistics_table["definition"]=definition
            statistics_table["year"]=yr
            tmp=out.with_suffix(".tmp")
            statistics_table.to_csv(tmp,index=False)
            tmp.replace(out)
            print("R2_EVENT_ENDPOINT_SUMMARY",definition,yr,len(statistics_table),flush=True)
        if V2_RECEIPT.exists():
            from .common import read_json
            files=sorted(DEST.glob("*_????.csv"))
            if len(files)==read_json(V2_RECEIPT)["partitions"]:
                full=pd.concat([pd.read_csv(f) for f in files],ignore_index=True)
                full.to_csv(ROOT/"tables/event_endpoint_comparison.csv",index=False)
                save_json(DEST/"receipt.json",{"status":"PASS","rows":len(full),"partitions":len(files),
                    "scope":"Endpoint aggregation and direct standardized contrasts on equal nominal slots. Source common spatial support and cross-year supplementation are separate tasks.",
                    "artifact":"tables/event_endpoint_comparison.csv","provenance":provenance([Path(__file__)])})
                break
        time.sleep(20)


if __name__=="__main__":
    main()
