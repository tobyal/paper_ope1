"""Evaluate round-two lag models on opened roles and audit ecological negative controls."""
import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from .common import EMBARGO, OPENED, PRIOR, ROOT, day, parquet_atomic, provenance, save_json, split_registry
from .common_transfer import ROLES
from .distributed_lag import CACHE, DEST as LAG, design, make_lags, observed
from .event_view import load_events
from .hydro import END, START, V1
from .observation_resume import summarize
from .sequence_data import PACK, legal_target_windows
from .sequence_models import Data, capped_stratified, find_windows
from .sif_audit import DEST as SIF

OUT=ROOT/"runs/lag_placebo_resume"


def e04():
    dest=OUT/"E04_lag_transfer"
    dest.mkdir(parents=True,exist_ok=True)
    metrics=[]
    errors=pd.read_csv(LAG/"development_errors.csv")
    for mi,metric in enumerate(("evi","gpp")):
        data=Data("T2",24,1,"dev_time_2",42)
        tab=np.load(CACHE/(metric+".npy"),mmap_mode="r")
        for role in ("dev_time_2","temporal","spatial_local_calibration","joint_local_calibration"):
            y0,y1,space,_=ROLES[role]
            times=legal_target_windows(data.cal,"T2",1)
            sites=np.flatnonzero(data.grid.space_reserved.eq(space).to_numpy())
            times=times[np.isin(data.cal[times,3],range(y0,y1+1))]
            query=find_windows(data.y,data.cal,sites,times,1,data.season)
            use=capped_stratified(query,data.grid,data.cal,100000,np.random.default_rng(72))
            x,c,_=make_lags(tab,data.cal,use,mi+1)
            keep=np.isfinite(x).all(axis=(1,2))
            for kind in ("NF","PF","PF−NF"):
                y=observed(data,use,mi,kind)
                ok=keep&np.isfinite(y)
                design_true=data.grid.iloc[use[ok,1]][["grid_id","block_2","block_4","region"]].copy()
                design_true["observation"]=y[ok];design_true["origin"]=use[ok,0]
                for nonlinear,name in [(False,"linear distributed lag"),(True,"nonlinear cross-basis")]:
                    sub=errors[(errors.metric.eq(metric))&(errors.target.eq(kind))&(errors.method.eq(name))]
                    alpha=sub.assign(skill=sub.mae/sub.baseline_mae).groupby("penalty").skill.mean().idxmin()
                    p=LAG/f"dev_time_2_{metric}_{kind}_{int(nonlinear)}_{int(alpha)}.joblib"
                    o=joblib.load(p)
                    X=design(x[ok],c[ok],(o["center"],o["scale"]),nonlinear)
                    estimate=o["model"].predict(X)
                    design_true[name]=estimate
                    design_true["delta"]=np.abs(estimate-y[ok])-np.abs(y[ok])
                    metrics.append({"metric":metric,"target":kind,"role":role,"model":name,"develop_penalty":alpha,
                                 "full_origins":len(query),"evaluated_origins":len(use),"mae":float(np.abs(estimate-y[ok]).mean()),
                                 "natural_exposure_coverage":float(keep.mean()),**summarize(design_true,"delta")})
                parquet_atomic(design_true,dest/f"{metric}_{role}_{kind}.parquet")
            print("E04_OPENED_LAG",role,metric,len(use),flush=True)
    pd.DataFrame(metrics).to_csv(dest/"results.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(metrics),
             "scope":"Retrospective role comparison with dev-selected penalty and fixed dev_time_2 DLM/DLNM weights. A second observation does not supply future predictor calibration.",
             "provenance":provenance([Path(__file__)])})


def concordance():
    dest=OUT/"G04_product_coupling"
    dest.mkdir(parents=True,exist_ok=True)
    grid=split_registry()
    index=pd.Index(grid.grid_id)
    wx=np.load(PACK/"weather.npy",mmap_mode="r")
    raw=[]
    for y in (2018,2019,2020):
        p=SIF/f"{y}.parquet"
        d=pd.read_parquet(p,columns=["grid_id","block_2","region","year","slot","sif","joint_evi","joint_gpp"])
        g=index.get_indexer(d.grid_id)
        assert (g>=0).all()
        d[["soil","temp","vpd"]]=wx[(y-2003)*46+d.slot.to_numpy(int),g][:,[0,5,6]]
        d=d.join(grid.set_index("grid_id")["block_4"],on="grid_id",validate="many_to_one")
        raw.append(d)
    summary=[]
    fields=["soil","temp","vpd"]
    metrics=["sif","joint_evi","joint_gpp"]
    for left,right in zip(raw,raw[1:]):
        a=right.merge(left,on=["grid_id","block_2","block_4","region","slot"],suffixes=("_late","_early"),
                      validate="one_to_one")
        r=a[["grid_id","block_2","block_4","region","slot"]].copy()
        for c in fields+metrics:
            r[c]=a[c+"_late"]-a[c+"_early"]
        r=r.dropna().copy()
        y0=int(left.year.iloc[0]);y1=int(right.year.iloc[0])
        z=r[fields]
        s=np.maximum(z.std(),1e-8)
        z=(z-z.mean())/s
        Z=np.column_stack([np.ones(len(z)),z])
        for m in metrics:
            v=(r[m]-r[m].mean())/max(r[m].std(),1e-8)
            A=Z.T@Z
            inverse=np.linalg.inv(A)
            beta=inverse@(Z.T@v.to_numpy())
            result=Z.T*((v.to_numpy()-Z@beta)[None,:])
            out={"years":f"{y0}-{y1}","metric":m,"n":len(r),"grids":r.grid_id.nunique(),
                 "vpd_standardized_slope":beta[3],"temperature_standardized_slope":beta[2],"moisture_standardized_slope":beta[1]}
            for b in (2,4):
                mat=pd.DataFrame(result.T).groupby(r[f"block_{b}"].to_numpy()).sum().to_numpy()
                n=len(mat);se=np.sqrt(np.maximum(0,np.diag((inverse@(mat.T@mat)@inverse)*(n/(n-1)))))
                for i,k in enumerate(fields,1):
                    out[f"{k}_l_{b}"]=beta[i]-1.96*se[i]
                    out[f"{k}_u_{b}"]=beta[i]+1.96*se[i]
                out[f"blocks_{b}"]=n
            summary.append(out)
        parquet_atomic(r,dest/f"{y0}_{y1}_common_eco_sif.parquet")
    pd.DataFrame(summary).to_csv(dest/"results.csv",index=False)
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(summary),
        "scope":"Observed mixed SIF grid and EVI/GPP joint product support; adjacent-year differences with common exposure. MOD17 temperature and VPD are also required algorithm inputs. Shared climate covariance remains.",
        "sif_is_forest_specific":False,"provenance":provenance([Path(__file__)])})


def quiet_extension():
    dest=OUT/"G04_quiet_extension"
    dest.mkdir(parents=True,exist_ok=True)
    grid=split_registry()
    order=pd.Index(grid.grid_id)
    cal=np.load(PACK/"calendar.npy",allow_pickle=False)
    y=np.load(PACK/"ecology.npy",mmap_mode="r")
    rank=np.load(V1/"ranks/rootzone_1981_2002.npy",mmap_mode="r").reshape(len(grid),-1)
    events=load_events("r01").merge(grid[["grid_id","space_reserved","block_4"]],on="grid_id",validate="many_to_one")
    rows=[];samples=[]
    for year in OPENED:
        possible=[a for a in range(2003,min(year,2015)) if a not in EMBARGO]
        if not possible:
            continue
        f=events[events.year.eq(year)].copy().reset_index(drop=True)
        chosen=capped_stratified(np.column_stack([np.ones(len(f),dtype=int)*((year-2003)*46),order.get_indexer(f.grid_id)]),
                                grid,cal,24000,np.random.default_rng(year))
        keys,counts=np.unique(chosen[:,1],return_counts=True)
        p=pd.Series(counts,index=grid.grid_id.iloc[keys])
        a=np.arange(len(f))
        rng=np.random.default_rng(year)
        # Same pre-specified event sample for EVI and GPP.
        keep=f.grid_id.map(p).fillna(0).gt(0)&(rng.random(len(f))<.75)
        f=f.iloc[a[keep]].copy().reset_index(drop=True)
        site=order.get_indexer(f.grid_id)
        curr=int(day(f"{year}-01-01"))
        prev=START[f.onset_idx.to_numpy()]-curr
        low=START[f.dry_idx.to_numpy()]-curr
        stop=np.minimum(START[f.stop_idx.to_numpy()]-curr,low+32)
        frame=[]
        for j,metric in enumerate(("evi","gpp")):
            lim=j+1
            def calc(yr):
                t=np.flatnonzero(cal[:,3]==yr)
                first=int(day(f"{yr}-01-01"))
                start=cal[t,0]-first;end=cal[t,lim]-first
                e=y[t[:,None],site[None,:]][:,:,[j,j+2]].transpose(1,0,2)
                values=[]
                supports=[]
                for lo,hi in ((prev-32,prev),(low,stop)):
                    ok=(start[None,:]>=lo[:,None])&(end[None,:]<=hi[:,None])&np.isfinite(e).all(axis=2)
                    d=e[:,:,1]-e[:,:,0]
                    n=ok.sum(axis=1)
                    raw=np.divide(np.where(ok,d,0).sum(axis=1),n,out=np.full(len(n),np.nan),where=n>0)
                    values.append(raw);supports.append(ok)
                return values,supports
            recent,observed=calc(year)
            control=np.full((len(f),2),np.nan)
            donor=np.full(len(f),-1)
            for yr in reversed(possible):
                idx=np.flatnonzero(donor<0)
                if not len(idx): break
                dates=int(day(f"{yr}-01-01"))
                potential=calc(yr)
                counterpart,ct=potential
                equal=(observed[0]==ct[0]).all(axis=1)&(observed[1]==ct[1]).all(axis=1)
                pre_indices=np.searchsorted(START,dates+prev-32,side="right")-1
                end_indices=np.searchsorted(START,dates+stop)
                bounds=(pre_indices>=0)&(end_indices<=len(START))
                span=end_indices-pre_indices
                loc=pre_indices[:,None]+np.arange(max(1,int(span.max())))
                legal=loc<end_indices[:,None]
                r=rank[site[:,None],loc.clip(0,len(START)-1)]
                quiet=np.where(legal,np.isfinite(r)&(r>20),True).all(axis=1)
                ok=(donor<0)&equal&bounds&quiet&np.isfinite(counterpart[0])&np.isfinite(counterpart[1])
                control[ok,0]=counterpart[0][ok];control[ok,1]=counterpart[1][ok];donor[ok]=yr
            result=f[["hydro_event_id","grid_id","block_2","block_4","region","drought_type"]].copy()
            result["year"]=year;result["metric"]=metric;result["quiet_donor_year"]=donor
            result["pre_placebo"]=recent[0]-control[:,0]
            result["observed_matched_difference"]=(recent[1]-recent[0])-(control[:,1]-control[:,0])
            result["pre_has_obs"]=np.isfinite(recent[0])
            result["both_have_obs"]=np.isfinite(recent[0])&np.isfinite(recent[1])
            frame.append(result)
            for typ,q in result.groupby("drought_type",observed=True):
                for name in ("pre_placebo","observed_matched_difference"):
                    rows.append({"metric":metric,"year":year,"type":typ,"target":name,"event_candidates":len(q),
                                 "supported_observed":int(q.both_have_obs.sum()),"quiet_match":int(q.quiet_donor_year.ge(2003).sum()),
                                 **summarize(q,name)})
        of=pd.concat(frame,ignore_index=True)
        parquet_atomic(of,dest/f"quiet_attempts_{year}.parquet")
        print("G04_QUIET_YEAR_ACTUAL",year,len(of),int(of.quiet_donor_year.ge(2003).sum()),flush=True)
    s=pd.DataFrame(rows)
    s.to_csv(dest/"results.csv",index=False)
    legacy=PRIOR/"runs/completion_r03/tables/quiet_window_effects.csv"
    save_json(dest/"receipt.json",{"status":"PASS","rows":len(s),"old_reference":str(legacy),
         "quiet_rule":"Real strictly earlier same-grid same-calendar eligible composites. Both window masks must match exactly; all paired comparator window ranks above P20. Pre-placebo is a negative-control contrast.",
         "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("branch",choices=["lag","quiet","product"])
    {"lag":e04,"quiet":quiet_extension,"product":concordance}[p.parse_args().branch]()
