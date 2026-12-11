"""Observed common-support comparisons and block bootstrap for Round 2."""
import argparse
from pathlib import Path
import warnings

import numpy as np
import pandas as pd

from .common import CFG, OPENED, ROOT, day, parquet_atomic, provenance, save_json, split_registry
from .ecology_stats import DEST as PANEL, original_states
from .event_view import RESULT as EVENTS, load_events
from .hydro import END, START
from .panel import V3, V4
from .sequence_data import PACK

OUT=ROOT/"runs/observation_resume"
YEARS=tuple(range(2003,2015))


def summarize(data, col, weighted=False, nboot=1500):
    g=data[data[col].notna()].copy()
    if g.empty:
        return {"n":0,"grids":0,"blocks_2":0,"blocks_4":0}
    w=g.w.to_numpy(dtype=float) if weighted else np.ones(len(g))
    g["_w"]=w;g["_y"]=w*g[col].to_numpy()
    q=g.groupby(["grid_id","block_2","block_4"],observed=True)[["_w","_y"]].sum().reset_index()
    q=q[q._w.gt(0)].copy()
    if q.empty:
        return {"n":len(g),"grids":0,"blocks_2":0,"blocks_4":0}
    mu=q._y/q._w
    q["_w"]=q._w/g.groupby("grid_id",observed=True).size().reindex(q.grid_id).to_numpy() if weighted else 1.
    q["_y"]=q._w*mu
    ans={"n":len(g),"grids":len(q),"effect":q._y.sum()/q._w.sum()}
    for b in (2,4):
        tab=q.groupby(f"block_{b}",observed=True)[["_y","_w"]].sum().to_numpy()
        count=len(tab)
        ans[f"blocks_{b}"]=count
        if len(q)<100 or count<10:
            ans.update({f"lo_{b}":np.nan,f"hi_{b}":np.nan,f"p_{b}":np.nan})
            continue
        i=np.random.default_rng(922+b).integers(count,size=(nboot,count))
        z=tab[i].sum(axis=1)
        sims=z[:,0]/z[:,1]
        lower,upper=np.quantile(sims,[.025,.975])
        p=2*min((np.sum(sims>=0)+1)/(len(sims)+1),(np.sum(sims<=0)+1)/(len(sims)+1))
        ans.update({f"lo_{b}":lower,f"hi_{b}":upper,f"p_{b}":min(p,1)})
    return ans


def table(name, rows):
    dest=OUT/name
    dest.mkdir(parents=True,exist_ok=True)
    a=pd.DataFrame(rows)
    assert not a.empty, name
    a.to_csv(dest/"results.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","analysis":name,"rows":len(a),
                 "two_scale_spatial_bootstrap":1500,"restricted_years_read":False,
                 "provenance":provenance([Path(__file__)])})
    print("BCH_OBSERVED",name,len(a),flush=True)


def compare_joint():
    grid=split_registry()[["grid_id","block_4"]]
    summaries=[];correlations=[];peaks=[];selection=[]
    ledger=load_events("r01")
    for year in OPENED:
        src=V3/f"year={year}"/"panel.parquet"
        v=pd.read_parquet(src,columns=["grid_id","forest_type","slot","period_start_day","gpp_period_end_exclusive",
              "joint_evi_observation_doy_min","joint_evi_observation_doy_max","joint_evi_observed","joint_gpp_observed"])
        start=int(day(f"{year}-01-01"))
        j0=start+v.joint_evi_observation_doy_min-1
        j1=start+v.joint_evi_observation_doy_max-1
        v["joint_dates_within_gpp"]=v.joint_evi_observed&v.joint_gpp_observed&j0.ge(v.period_start_day)&j1.lt(v.gpp_period_end_exclusive)
        v=v.groupby(["grid_id","slot"],observed=True).joint_dates_within_gpp.agg(["sum","size"]).reset_index()
        v["native_common_date"]=v["sum"].eq(2)&v["size"].eq(2)
        src=PANEL/f"year={year}"/"pair.parquet"
        f=pd.read_parquet(src,columns=["grid_id","slot","block_2","cohort","metric","phase","standardized"],
                          filters=[("space_reserved","==",False)])
        for sup,x in f.groupby("cohort",observed=True):
            e=x[x.metric.eq("evi")].drop(columns=["cohort","metric","phase"])
            g=x[x.metric.eq("gpp")][["grid_id","slot","standardized","phase"]]
            z=e.merge(g,on=["grid_id","slot"],suffixes=("_e","_g"),validate="one_to_one")
            z=z.merge(v[["grid_id","slot","native_common_date"]],on=["grid_id","slot"],validate="one_to_one")
            z=z.merge(grid,on="grid_id",validate="many_to_one")
            z["matched"]=z.standardized_e.notna()&z.standardized_g.notna()
            selection.append({"year":year,"source":sup,"joint_date_n":int(z.native_common_date.sum()),
                         "either_metric_n":int(z[["standardized_e","standardized_g"]].notna().any(axis=1).sum()),
                         "both_n":int(z.matched.sum()),"both_native_date_n":int((z.native_common_date&z.matched).sum())})
            for rule in ("metric_pair_nominal","joint_qa_exact_date"):
                if rule=="joint_qa_exact_date" and sup!="joint":
                    continue
                zz=z[z.matched&(z.native_common_date if rule=="joint_qa_exact_date" else True)].copy()
                zz["gpp_minus_evi_std"]=zz.standardized_g-zz.standardized_e
                zz["direction_agreement"]=(np.sign(zz.standardized_e)==np.sign(zz.standardized_g)).astype(float)
                for phase,vv in [("all",zz),*zz.groupby("phase",observed=True)]:
                    for est in ("gpp_minus_evi_std","direction_agreement"):
                        summaries.append({"year":year,"support":rule,"estimate":est,"phase":phase,**summarize(vv,est)})
                if rule=="joint_qa_exact_date":
                    for lag in (-2,-1,0,1,2):
                        donor=zz[["grid_id","slot","standardized_g"]].copy()
                        donor["slot"]=donor.slot-lag
                        j=zz[["grid_id","slot","block_2","block_4","standardized_e"]].merge(donor,on=["grid_id","slot"],validate="one_to_one")
                        if len(j):
                            # Correlation and sign agreement on whole issued composites.
                            correlations.append({"year":year,"lag_gpp_slots":lag,"n":len(j),"grids":j.grid_id.nunique(),
                                 "blocks_2":j.block_2.nunique(),"pearson":j.standardized_e.corr(j.standardized_g),
                                 "sign_agreement":(np.sign(j.standardized_e)==np.sign(j.standardized_g)).mean()})
                    event=ledger[ledger.year.eq(year)][["hydro_event_id","dry_idx"]].copy()
                    event["anchor_day"]=START[event.dry_idx]
                    tpath=ROOT/"runs/B02/three_anchor_trajectories"/f"year={year}"/"trajectories.parquet"
                    a=pd.read_parquet(tpath,columns=["grid_id","event_id","relative_start","metric","phase","pair_anomaly","anchor"],
                                       filters=[("anchor","==","first_low")])
                    a=a[a.phase.isin(["intensification","low","post"])].merge(event,left_on="event_id",right_on="hydro_event_id",validate="many_to_one")
                    a["day"]=(a.relative_start+a.anchor_day-start)
                    a=a[(a.day%8==0)&a.day.between(0,360)].copy()
                    a["slot"]=a.day//8
                    a=a.merge(zz[["grid_id","slot","standardized_g","standardized_e"]],on=["grid_id","slot"],validate="many_to_one")
                    a["standardized"]=np.where(a.metric.eq("evi"),a.standardized_e,a.standardized_g)
                    ks=["event_id","grid_id","relative_start","phase"]
                    same=a.pivot_table(index=ks,columns="metric",values="standardized",aggfunc="first").dropna(subset=["evi","gpp"]).reset_index()
                    if not same.empty:
                        z1=same.sort_values("evi").drop_duplicates("event_id")[["event_id","grid_id","relative_start"]].rename(columns={"relative_start":"minimum_start_e"})
                        z2=same.sort_values("gpp").drop_duplicates("event_id")[["event_id","relative_start"]].rename(columns={"relative_start":"minimum_start_g"})
                        joined=z1.merge(z2,on="event_id",validate="one_to_one")
                        joined["difference_days"]=joined.minimum_start_g-joined.minimum_start_e
                        peaks.append(joined.assign(year=year))
        print("B05_NATIVE_JOINT",year,selection[-1],flush=True)
    table("B05_native_date_and_metric",summaries)
    path=OUT/"B05_native_date_and_metric"
    pd.DataFrame(selection).to_csv(path/"coverage.csv",index=False)
    pd.DataFrame(correlations).to_csv(path/"lag_associations.csv",index=False)
    if peaks:
        actual=pd.concat(peaks,ignore_index=True)
        parquet_atomic(actual,path/"peak_intervals.parquet")
        actual.groupby("year").difference_days.agg(["size","median","mean","min","max"]).to_csv(path/"peak_timing.csv")


def event_and_panel():
    g=split_registry()[["grid_id","block_2","block_4","region","space_reserved","development_fold"]]
    window=[8,16,32,64]
    meta=["hydro_event_id","grid_id","year","forest_type","metric","drought_type","dry_pentads"]
    features=[f"{p}_{n}_{src}" for n in window for p in ("pre","dry","post")
              for src in ("pair_count","median_anomaly")]
    area=np.load(PACK/"area.npy",mmap_mode="r")
    grid_index=pd.Index(g.grid_id)
    estimates=[];coverage=[];environment=[];all_data=[]
    for year in OPENED:
        f=pd.read_parquet(EVENTS/f"definition=r01/year={year}/events.parquet",columns=meta+features)
        a=f[f.forest_type.eq("natural")].drop(columns="forest_type")
        b=f[f.forest_type.eq("planted")][["hydro_event_id","metric",*features]]
        a=a.merge(b,on=["hydro_event_id","metric"],suffixes=("_nf","_pf"),validate="one_to_one")
        a=a.merge(g,on="grid_id",validate="many_to_one")
        a["w"]=area[year-2003,grid_index.get_indexer(a.grid_id)].min(axis=1)
        length=pd.cut(a.dry_pentads,[0,2,4,8,np.inf],labels=["1-2","3-4","5-8","9+"],include_lowest=True)
        a["dry_length_pentads"]=length
        for metric,r in a.groupby("metric",observed=True):
            for n in window:
                for z in (1,2):
                    c=r[f"pre_{n}_pair_count_nf"].ge(z)&r[f"dry_{n}_pair_count_nf"].ge(z)
                    d=r.loc[c,["grid_id","hydro_event_id","block_2","block_4","region","drought_type","dry_length_pentads","w"]].copy()
                    d["response"]=(r[f"dry_{n}_median_anomaly_pf"]-r[f"dry_{n}_median_anomaly_nf"]-
                        r[f"pre_{n}_median_anomaly_pf"]+r[f"pre_{n}_median_anomaly_nf"])[c]
                    for weight in (False,True):
                        estimates.append({"year":year,"metric":metric,"min_periods":z,"window":n,"weight":"area" if weight else "grid",
                                             **summarize(d,"response",weight,nboot=1500)})
                    if n==32:
                        all_data.append(d.assign(year=year,metric=metric,min_periods=z))
                for q,r0 in r.groupby("dry_length_pentads",observed=True):
                    coverage.append({"year":year,"metric":metric,"window":n,"length_pentads":str(q),"events":len(r0),
                        "pre_dry_1":int((r0[f"pre_{n}_pair_count_nf"].ge(1)&r0[f"dry_{n}_pair_count_nf"].ge(1)).sum()),
                        "pre_dry_2":int((r0[f"pre_{n}_pair_count_nf"].ge(2)&r0[f"dry_{n}_pair_count_nf"].ge(2)).sum()),
                        "dry_only_1":int(r0[f"dry_{n}_pair_count_nf"].ge(1).sum())})
        f=pd.read_parquet(V4/f"year={year}"/"pairs.parquet",columns=["grid_id","region","block_2","block_4","slot",
             "target_area_m2_nf","target_area_m2_pf","elevation_mean_nf","elevation_mean_pf","slope_mean_nf","slope_mean_pf",
             "historical_stability_fraction_nf","historical_stability_fraction_pf","individual_evi_pf_minus_nf","individual_gpp_pf_minus_nf"])
        f["w"]=f[["target_area_m2_nf","target_area_m2_pf"]].min(axis=1)
        for metric in ("evi","gpp"):
            col=f"individual_{metric}_pf_minus_nf"
            for weight in (False,True):
                estimates.append({"year":year,"metric":metric,"min_periods":np.nan,"window":"native",
                        "weight":"area" if weight else "grid",**summarize(f,col,weight,nboot=1500)})
            f["selected"]=f[col].notna()
            subset=[x for x in f.columns if x.endswith(("_nf","_pf")) and not x.startswith("individual")]
            for (region,present),group in f.groupby(["region","selected"],observed=True):
                for col in subset:
                    environment.append({"year":year,"metric":metric,"region":region,"observed_pair":present,
                          "attribute":col,"rows":len(group),"observed":int(group[col].notna().sum()),"mean":group[col].mean()})
        print("C01_PAIR_SUPPORT",year,len(a),len(f),flush=True)
    table("C01_event_and_slot",estimates)
    out=OUT/"C01_event_and_slot"
    pd.DataFrame(coverage).to_csv(out/"short_event_coverage.csv",index=False)
    pd.DataFrame(environment).to_csv(out/"covariate_selection.csv",index=False)
    all_data=pd.concat(all_data,ignore_index=True)
    parquet_atomic(all_data,out/"r01_common_event_targets.parquet")
    # Independently vary year and region using pre-registered 32-day endpoints.
    rob=[]
    for (metric,minp),f in all_data.groupby(["metric","min_periods"],observed=True):
        for retain in ("all","exclude_2014","2014_only"):
            z=f if retain=="all" else f[f.year.ne(2014) if retain=="exclude_2014" else f.year.eq(2014)]
            rob.append({"metric":metric,"min_periods":minp,"dimension":"2014","removed":retain,**summarize(z,"response")})
        for axis in ("year","region"):
            z=f[f.year.le(2014)]
            for value in z[axis].unique():
                rob.append({"metric":metric,"min_periods":minp,"dimension":axis,"removed":value,
                            **summarize(z[z[axis].ne(value)],"response")})
    table("H03_observed_cluster_leaveout",rob)


def seasonal_dry():
    grid=split_registry()
    state=original_states(pd.Index(grid.grid_id))
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    y=np.load(PACK/"ecology.npy",mmap_mode="r")
    usable={}
    for year in YEARS:
        time=np.flatnonzero(cal[:,3]==year)
        seen=np.isfinite(y[time])
        notdry=np.ones_like(seen)
        for i,t in enumerate(time):
            for j,end in enumerate((1,2,1,2)):
                pos=np.flatnonzero((START<cal[t,end])&(END>cal[t,0]))
                notdry[i,:,j]=~np.isin(state[:,pos],(1,2)).any(axis=1)
        usable[year]=np.where(seen&notdry,y[time],np.nan)
    results=[]
    for year in OPENED:
        yr=[x for x in YEARS if x!=year]
        refs=np.stack([y[cal[:,3]==x] for x in yr])
        dry_removed=np.stack([usable[x] for x in yr])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",RuntimeWarning)
            ref=np.nanmedian(refs,axis=0)
            alt=np.nanmedian(dry_removed,axis=0)
        before=np.isfinite(refs).sum(axis=0)
        after=np.isfinite(dry_removed).sum(axis=0)
        del refs,dry_removed
        measure=y[cal[:,3]==year]
        obs=np.isfinite(measure)
        legal=obs&(before>=4)
        common=legal&(after>=4)
        for k,(forest,metric,minimum) in enumerate([("NF","EVI",.02),("NF","GPP",.00002),("PF","EVI",.02),("PF","GPP",.00002)]):
            week,g=np.nonzero(common[:,:,k])
            observed=measure[week,g,k]; b=ref[week,g,k]; a=alt[week,g,k]
            x=grid.iloc[g][["grid_id","block_2","block_4","space_reserved"]].copy()
            x["difference"]=b-a
            x["normal_anomaly"]=observed-b
            x["dry_excluded_anomaly"]=observed-a
            relative=(b>minimum)&(a>minimum)
            x["relative_difference"]=np.where(relative,(observed-a)/a-(observed-b)/b,np.nan)
            for col in ("difference","normal_anomaly","dry_excluded_anomaly","relative_difference"):
                results.append({"year":year,"metric":metric,"forest":forest,"kind":col,"min_positive_reference":minimum,
                    "fit_years":",".join(map(str,yr)),"eligible_natural":int(legal[:,:,k].sum()),
                    "eligible_dry_removed":int(common[:,:,k].sum()),**summarize(x,col)})
        print("B01_DRY_REFERENCE",year,int(common.sum()),flush=True)
    table("B01_dry_reference",results)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("analysis",choices=["joint","pair","dry_reference"])
    {"joint":compare_joint,"pair":event_and_panel,"dry_reference":seasonal_dry}[p.parse_args().analysis]()
