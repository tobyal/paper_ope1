"""National descriptive water exposure, with documented historical references."""
import datetime as dt
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import META, ROOT, PROTOCOL, days, date_strings, grids, json_atomic, parquet_atomic, require_frozen, sha
from confirmation_hydro import RUN as R02, YEARS, START, END, climate
from hydro import candidates, cvp_year, frozen_identity

RUN = ROOT/"runs"/"completion_r03"
REFERENCES={"fixed":(1981,2002),"historical":(1990,2020)}


def register():
    require_frozen()
    RUN.mkdir(parents=True,exist_ok=True)
    hashes={"completion_protocol":sha(ROOT/"completion_protocol.json"),
            "discovery_protocol":sha(ROOT/"protocol.json"),
            "confirmation_receipt":sha(R02/"complete.json"),
            "dataset_version":sha(META/"dataset_version.json")}
    p=RUN/"registration.json"
    if p.exists():
        if json.loads(p.read_text())["hashes"]!=hashes:
            raise RuntimeError("R03 source or protocol changed")
    else:
        json_atomic(p,{"utc":dt.datetime.now(dt.timezone.utc).isoformat(),
            "status":"after_r02_unblinding","hashes":hashes})


def rank(matrix, lo, hi):
    ref_mask=(YEARS>=lo)&(YEARS<=hi)
    need=int(np.ceil(.85*ref_mask.sum()))
    ranks=np.full((len(matrix),len(YEARS)*73),np.nan,np.float32)
    for i in range(0,len(matrix),256):
        x=matrix[i:i+256]
        reference=x[:,ref_mask]
        n=np.isfinite(reference).sum(axis=1)
        for y in range(len(YEARS)):
            t=x[:,y:y+1]
            less=(reference<t).sum(axis=1)
            tied=(reference==t).sum(axis=1)
            ranks[i:i+256,y*73:(y+1)*73]=np.where(
                (n>=need)&np.isfinite(t[:,0]),100*(less+.5*tied)/np.maximum(n,1),np.nan)
    return ranks


def event_table(grid,ranks,soil,ref):
    rows=[]
    widths=END-START+1
    for g,p,s in zip(grid.itertuples(index=False),ranks,soil.reshape(len(grid),-1)):
        for onset,dry,minimum,stop,status,recovered in candidates(p):
            year=int(YEARS[(onset if onset>=0 else dry)//73])
            if year<1991:
                continue
            slope=(40-float(p[minimum]))/(minimum-onset) if onset>=0 else np.nan
            duration=int(END[stop-1]-START[onset]+1) if onset>=0 else np.nan
            recovery=int(START[stop]-START[minimum]) if recovered else np.nan
            rows.append((f"{g.grid_id}:{START[dry]}",g.grid_id,g.region,g.block_2,year,onset,dry,
                minimum,stop,status,("FD" if slope>=5 else "SD") if onset>=0 else "unknown",
                stop-dry,slope,duration,recovery,float(p[minimum]),float(s[minimum]),
                float(np.dot(20-p[dry:stop],widths[dry:stop]))))
    frame=pd.DataFrame.from_records(rows,columns=["hydro_event_id","grid_id","region","block_2","year",
        "onset_idx","dry_idx","minimum_idx","stop_idx","status","drought_type","dry_pentads",
        "speed_pp_per_pentad","duration_days","hydro_recovery_days","first_minimum_percentile",
        "first_minimum_soil_m3_m3","below20_deficit_percentile_days"])
    assert frame.hydro_event_id.is_unique
    for name,idx in [("onset",frame.onset_idx),("dry_start",frame.dry_idx),("first_minimum",frame.minimum_idx)]:
        frame[name]=pd.Series(date_strings(START[np.maximum(idx,0)])).where(idx.ge(0))
    frame["last_drought_day"]=date_strings(END[frame.stop_idx-1])
    recovery=frame.hydro_recovery_days.notna()
    frame["recovery_pentad_start"]=pd.Series(date_strings(START[np.minimum(frame.stop_idx,len(START)-1)])).where(recovery)
    frame["recovery_pentad_end"]=pd.Series(date_strings(END[np.minimum(frame.stop_idx,len(END)-1)])).where(recovery)
    frame["reference"]=ref
    final=frame[frame.status.eq("accepted")].sort_values(["grid_id","onset_idx"])
    previous=final.groupby("grid_id").stop_idx.shift()
    assert (previous.isna()|previous.le(final.onset_idx)).all()
    return frame


def overlaps(a,b,lo,hi):
    return np.maximum(0,np.minimum(b,hi)-np.maximum(a,lo))


def exposure(events,ranks,grid,identity,reference):
    rows=[];monthly=[];by_block=[]
    index=pd.Index(grid.grid_id)
    block_ids,block_names=pd.factorize(grid.block_2,sort=True)
    complete=np.isfinite(ranks).reshape(len(grid),40,73).all(axis=2)
    accepted=events[events.status.eq("accepted")]
    regions=grid.region.to_numpy()
    categories=["national","both_eligible",*sorted(grid.region.unique())]
    for year in range(1991,2021):
        iy=year-1981
        lo=int(days(f"{year}-01-01"));hi=int(days(f"{year+1}-01-01"))
        month_lo=[int(days(dt.date(year,m,1))) for m in range(1,13)]
        month_hi=month_lo[1:]+[hi]
        maps=identity.loc[cvp_year(year)].reindex(grid.grid_id)
        valid=complete[:,iy]
        together=maps.natural_eligible.to_numpy(bool)&maps.planted_eligible.to_numpy(bool)
        e=accepted[(accepted.onset_idx<(iy+1)*73)&(accepted.stop_idx>iy*73)]
        for dtype in ("FD","SD"):
            d=e[e.drought_type.eq(dtype)]
            take=index.get_indexer(d.grid_id)
            a=START[d.onset_idx]; b=END[d.stop_idx-1]+1
            onset=a>=lo
            bins=lambda weights:np.bincount(take,weights,minlength=len(grid))
            event_count=bins(onset)
            duration_sum=bins(np.where(onset,d.duration_days,0))
            recovery_sum=bins(np.where(onset,d.hydro_recovery_days,0))
            day_overlap=np.vstack([bins(overlaps(a,b,l,h)) for l,h in zip(month_lo,month_hi)])
            assert np.all(day_overlap<=np.asarray(month_hi)[:,None]-np.asarray(month_lo)[:,None])
            drought_days=day_overlap.sum(axis=0)
            for forest in ("natural","planted"):
                base=maps[forest+"_eligible"].to_numpy(bool)&valid
                area=maps[forest+"_mapped_area"].to_numpy(float)
                for c in categories:
                    mask=base if c=="national" else base&(together if c=="both_eligible" else regions==c)
                    count=int(mask.sum())
                    if count==0:
                        continue
                    grid_days=count*(hi-lo)
                    weights=area[mask]
                    assert (weights>0).all()
                    values=[event_count[mask].sum(),duration_sum[mask].sum(),recovery_sum[mask].sum(),
                        drought_days[mask].sum(),grid_days,np.dot(drought_days[mask],weights),weights.sum()*(hi-lo)]
                    if c=="national":
                        vectors=[np.ones(count),event_count[mask],duration_sum[mask],recovery_sum[mask],
                                 drought_days[mask],np.full(count,hi-lo)]
                        totals=[np.bincount(block_ids[mask],v,minlength=len(block_names)) for v in vectors]
                        by_block.extend((reference,year,forest,dtype,block_names[k],*(t[k] for t in totals))
                                        for k in np.flatnonzero(totals[0]))
                    for m,(l,h) in enumerate(zip(month_lo,month_hi)):
                        v=day_overlap[m,mask]
                        monthly.append((reference,year,m+1,c,forest,dtype,count,
                            100*v.sum()/((h-l)*count),100*np.dot(v,weights)/((h-l)*weights.sum())))
                    rows.append((reference,year,c,forest,dtype,count,*values))
    return (
        pd.DataFrame(rows,columns=["reference","year","region","forest_type","drought_type","grid_years",
            "events","duration_sum_days","recovery_sum_days","identified_drought_days","observed_grid_days",
            "area_weighted_drought_days_m2","area_weighted_grid_days_m2"]),
        pd.DataFrame(monthly,columns=["reference","year","month","region","forest_type","drought_type",
            "grid_count","mpdd_equal_grid_pct","mpdd_forest_area_weighted_pct"]),
        pd.DataFrame(by_block,columns=["reference","year","forest_type","drought_type","block",
            "grid_years","events","duration_sum_days","recovery_sum_days","identified_drought_days","observed_grid_days"]),
    )


def aggregate(yearly):
    years=np.arange(1991,2021,5)
    results=[]
    for label,f in [("1991–2020",yearly),*((f"{y}–{y+4}",yearly[yearly.year.between(y,y+4)]) for y in years)]:
        keys=["reference","region","forest_type","drought_type"]
        g=f.groupby(keys,as_index=False).sum(numeric_only=True).drop(columns="year")
        g["period"]=label
        g["events_per_five_grid_years"]=5*g.events/g.grid_years
        g["mean_duration_days"]=g.duration_sum_days/g.events.replace(0,np.nan)
        g["mean_hydro_recovery_days"]=g.recovery_sum_days/g.events.replace(0,np.nan)
        g["mpdd_equal_grid_pct"]=100*g.identified_drought_days/g.observed_grid_days
        g["mpdd_forest_area_weighted_pct"]=100*g.area_weighted_drought_days_m2/g.area_weighted_grid_days_m2
        results.append(g)
    return pd.concat(results,ignore_index=True)


def differences(blocks):
    rows=[]
    fields=["grid_years","events","duration_sum_days","recovery_sum_days","identified_drought_days","observed_grid_days"]
    for (ref,dtype),g in blocks.groupby(["reference","drought_type"]):
        vals=g.groupby(["block","forest_type"])[fields].sum().unstack(fill_value=0)
        rng=np.random.default_rng(PROTOCOL["seed"])
        w=rng.multinomial(len(vals),np.full(len(vals),1/len(vals)),size=3000)
        n=vals.xs("natural",axis=1,level=1).to_numpy()
        p=vals.xs("planted",axis=1,level=1).to_numpy()
        def summarize(a):
            return np.array([5*a[...,1]/a[...,0],a[...,2]/a[...,1],a[...,3]/a[...,1],100*a[...,4]/a[...,5]])
        point=summarize(p.sum(axis=0))-summarize(n.sum(axis=0))
        interval=np.quantile(summarize(w@p)-summarize(w@n),[.025,.975],axis=1)
        for i,name in enumerate(("frequency_per_five_grid_years","duration_days","hydro_recovery_days","mpdd_pp")):
            rows.append((ref,dtype,name,len(vals),point[i],*interval[:,i]))
    return pd.DataFrame(rows,columns=["reference","drought_type","metric","blocks","pf_minus_nf","lo95","hi95"])


def plot(frame):
    f=frame[(frame.region=="national")&frame.period.ne("1991–2020")]
    plots=RUN/"figures";plots.mkdir(exist_ok=True)
    fig,axs=plt.subplots(1,2,figsize=(9,3.4),layout="constrained")
    for dtype,ax in zip(("FD","SD"),axs):
        for (ref,typ),g in f[f.drought_type.eq(dtype)].groupby(["reference","forest_type"]):
            g=g.sort_values("period")
            ax.plot(g.period,g.events_per_five_grid_years,marker="o",
                    color="#2a7779" if typ=="natural" else "#b05f37",
                    linestyle="-" if ref=="fixed" else "--",label=f"{typ} · {ref}")
        ax.tick_params(axis="x",labelrotation=35)
        ax.set_title(dtype)
        ax.set_ylabel("Events per five grid-years")
    axs[-1].legend(fontsize=7,frameon=False)
    fig.savefig(plots/"national_water_exposure.png",dpi=180)
    plt.close(fig)


def main():
    register()
    grid=grids("all").reset_index(drop=True)
    matrix=climate(grid)
    identity=frozen_identity(grid)
    table=RUN/"tables";table.mkdir(exist_ok=True)
    results=[];months=[];blocks=[]
    for ref,interval in REFERENCES.items():
        ranks=rank(matrix,*interval)
        events=event_table(grid,ranks,matrix,ref)
        parquet_atomic(events,table/f"hydro_events_{ref}.parquet")
        if ref=="fixed":
            np.save(RUN/"fixed_ranks_through_2020.npy",ranks,allow_pickle=False)
        year,month,block=exposure(events,ranks,grid,identity,ref)
        results.append(year);months.append(month);blocks.append(block)
        print("R03_EXPOSURE",ref,len(events),events.status.value_counts().to_dict(),flush=True)
    yearly=pd.concat(results,ignore_index=True); full=aggregate(yearly)
    point=full[full.region.eq("both_eligible")]
    metrics=["grid_years","events","events_per_five_grid_years","mean_duration_days",
             "mean_hydro_recovery_days","mpdd_equal_grid_pct"]
    equality=point.pivot(index=["reference","period","drought_type"],columns="forest_type",values=metrics)
    for metric in metrics:
        assert np.allclose(equality[metric].natural,equality[metric].planted,equal_nan=True)
    yearly.to_csv(table/"hydro_exposure_annual.csv",index=False)
    full.to_csv(table/"hydro_exposure_summary.csv",index=False)
    pd.concat(months,ignore_index=True).to_csv(table/"hydro_mpdd_monthly.csv",index=False)
    differences(pd.concat(blocks,ignore_index=True)).to_csv(table/"hydro_exposure_contrasts.csv",index=False)
    plot(full)
    json_atomic(RUN/"hydro_complete.json",{"status":"PASS","years":[1991,2020],"grids":len(grid),
          "equal_grid_colocation_zero":"PASS","reference_code_sha256":sha(ROOT/"completion_hydro.py")})


if __name__=="__main__":
    main()
