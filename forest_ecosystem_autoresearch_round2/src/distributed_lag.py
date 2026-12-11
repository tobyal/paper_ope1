"""Distributed lag association on lawful native EVI/GPP single and paired support."""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from .common import CFG, DERIVED, ROOT, provenance, save_json, split_registry
from .hydro import END, START, V1, read_year
from .panel import overlap_weights, weather_for_periods
from .sequence_data import PACK
from .sequence_models import Data, capped_stratified

CACHE=DERIVED/"lag_exposure_v1"
DEST=ROOT/"runs/E01/development_lag_associations"
LAGS=(("0",0,0),("1–2",1,2),("3–4",3,4),("5–8",5,8),("9–16",9,16))
FIELDS=("root_pct","temperature_c","vpd_kpa")
FOLDS=("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2")


def exposure():
    CACHE.mkdir(parents=True,exist_ok=True)
    calendar=np.load(PACK/"calendar.npy",allow_pickle=False)
    grid=split_registry()
    r=CFG["water"]["reference_fixed"]
    rank=np.load(V1/"ranks"/f"rootzone_{r[0]}_{r[1]}.npy",mmap_mode="r").reshape(len(grid),-1)
    for k,metric in enumerate(("evi","gpp"),1):
        dest=CACHE/(metric+".npy")
        if dest.exists():
            continue
        tmp=CACHE/(metric+".tmp.npy")
        buf=np.lib.format.open_memmap(tmp,mode="w+",dtype=np.float32,shape=(len(calendar),len(grid),len(FIELDS)))
        for year in np.unique(calendar[:,3]):
            idx=calendar[:,3]==year
            start=calendar[idx,0];end=calendar[idx,k]
            climate,_=weather_for_periods(int(year),start,end,grid,read_year(year,grid))
            use=(END>start.min())&(START<end.max())
            w=overlap_weights(start,end,START[use],END[use]).astype(np.int16)
            values=rank[:,use]
            valid=np.isfinite(values)
            mass=np.where(valid,values,0)@w
            covered=valid.astype(np.int16)@w
            mean=np.divide(mass,covered,out=np.full(covered.shape,np.nan,np.float32),where=(covered==end-start))
            buf[idx]=np.stack([mean.T,climate["temperature_c_mean"].T,climate["vpd_kpa_mean"].T],axis=-1)
        buf.flush();del buf
        tmp.replace(dest)
        print("E01_EXPOSURE_SUPPORT",metric,flush=True)


def make_lags(tab,cal,ids,metric_index):
    site=ids[:,1];t=ids[:,0]
    issue=cal[t,0]
    out=[];date_support=[]
    for label,a,b in LAGS:
        indices=t[:,None]-np.arange(a,b+1)
        ok=indices>=0
        indices=np.maximum(indices,0)
        v=np.asarray(tab[indices,site[:,None]],np.float32)
        end=cal[indices,metric_index];start=cal[indices,0]
        w=end-start
        if a>0:
            ok&=end<=issue[:,None]
        valid=ok[:,:,None]&np.isfinite(v)
        needed=valid.all(axis=1)
        m=(np.where(valid,v,0)*w[:,:,None]).sum(axis=1)/w.sum(axis=1)[:,None]
        out.append(np.where(needed,m,np.nan))
        date_support.append((int((issue[:,None]-start).min()),int((issue[:,None]-start).max())))
    doy=(t%46)*8
    calendar=np.column_stack([np.sin(2*np.pi*doy/365.25),np.cos(2*np.pi*doy/365.25),(cal[t,3]-2003)/17])
    return np.stack(out,axis=1),calendar,date_support


def design(x,calendar,normal,nonlinear):
    z=(x-normal[0][None,None,:])/normal[1][None,None,:]
    pieces=[z]
    if nonlinear:
        for knot in (-1.0,0.0,1.0):
            pieces.append(np.maximum(z-knot,0))
    return np.column_stack([*(p.reshape(len(z),-1) for p in pieces),calendar])


def observed(data,ids,mi,kind):
    t,j=ids.T
    y=data.y[t,j]-data.season[t]
    return y[:,mi] if kind=="NF" else y[:,mi+2] if kind=="PF" else y[:,mi+2]-y[:,mi]


def cluster_moment(residual,block):
    delta=np.abs(residual)
    mu=delta.mean()
    totals=pd.Series(delta-mu).groupby(block).sum().to_numpy()
    b=len(totals)
    if b<2:
        return mu,np.nan
    return mu,np.sqrt(np.square(totals).sum()*b/(b-1))/len(delta)


def run():
    exposure();DEST.mkdir(parents=True,exist_ok=True)
    scores=[];effects=[];support=[]
    for fold in FOLDS:
        marker=DEST/f"{fold}_result.json"
        if marker.exists():
            from .common import read_json
            prior=read_json(marker);scores+=prior["scores"];effects+=prior["effects"];support+=prior["support"]
            continue
        data=Data("T2",24,1,fold,42)
        train=capped_stratified(data.train,data.grid,data.cal,140000,np.random.default_rng(42))
        valid=capped_stratified(data.dev,data.grid,data.cal,80000,np.random.default_rng(812))
        sw=[];ef=[];cv=[]
        for mi,metric in enumerate(("evi","gpp")):
            tab=np.load(CACHE/(metric+".npy"),mmap_mode="r")
            xr,cr,_=make_lags(tab,data.cal,train,mi+1)
            xv,ce,window=make_lags(tab,data.cal,valid,mi+1)
            tr=np.isfinite(xr).all(axis=(1,2))
            val=np.isfinite(xv).all(axis=(1,2))
            normal=(np.nanmean(xr,axis=(0,1)),np.nanstd(xr,axis=(0,1)))
            assert np.all(normal[1]>0)
            for lag,(days_lo,days_hi) in enumerate(window):
                for variable,exp in enumerate(FIELDS):
                    visible=int(np.isfinite(xv[:,lag,variable]).sum())
                    cv.append({"fold":fold,"metric":metric,"exposure":exp,"lag_bin":LAGS[lag][0],
                               "days_min":days_lo,"days_max":days_hi,"validation_exposure_present":visible,
                               "origins_in_sample":len(valid)})
            for nonlinear in (False,True):
                X=design(xr[tr],cr[tr],normal,nonlinear)
                Xe=design(xv[val],ce[val],normal,nonlinear)
                for kind in ("NF","PF","PF−NF"):
                    y=observed(data,train[tr],mi,kind)
                    z=observed(data,valid[val],mi,kind)
                    non=np.isfinite(y);known=np.isfinite(z)
                    assert non.sum()>100 and known.sum()>100
                    for alpha in (3,30):
                        fit=Ridge(alpha=alpha).fit(X[non],y[non])
                        prediction=fit.predict(Xe[known]);true=z[known]
                        block=data.grid.block_2.to_numpy()[valid[val][known,1]]
                        mae,se=cluster_moment(true-prediction,block)
                        method="nonlinear cross-basis" if nonlinear else "linear distributed lag"
                        sw.append({"fold":fold,"metric":metric,"target":kind,"method":method,"penalty":alpha,
                                   "n_train":int(non.sum()),"n_validation":int(known.sum()),"blocks":len(np.unique(block)),
                                   "mae":float(mae),"cluster_se_mae":float(se),"baseline_mae":float(np.abs(true).mean())})
                        name=f"{fold}_{metric}_{kind}_{int(nonlinear)}_{alpha}"
                        joblib.dump({"model":fit,"center":normal[0],"scale":normal[1],"lag_support":window},
                                    DEST/(name+".joblib"))
                        ref=np.broadcast_to(normal[0],(1,len(LAGS),len(FIELDS))).copy()
                        zero=np.zeros((1,3))
                        reference=fit.predict(design(ref,zero,normal,nonlinear))[0]
                        for variable,exp in enumerate(FIELDS):
                            limits=np.nanquantile(xr[:,:,variable],[.1,.5,.9])
                            for lag,desc in enumerate(LAGS):
                                for quant,level in zip((.1,.5,.9),limits):
                                    scenario=ref.copy()
                                    scenario[0,lag,variable]=level
                                    delta=fit.predict(design(scenario,zero,normal,nonlinear))[0]-reference
                                    ef.append({"fold":fold,"metric":metric,"target":kind,"method":method,"penalty":alpha,
                                               "exposure":exp,"lag_bin":desc[0],"training_quantile":quant,"level":float(level),
                                               "effect":float(delta),"unit":"EVI" if mi==0 else "kg C m-2 day-1"})
        save_json(marker,{"scores":sw,"effects":ef,"support":cv})
        scores+=sw;effects+=ef;support+=cv
        print("E01_DISTRIBUTED_LAGS",fold,len(sw),len(ef),flush=True)
    pd.DataFrame(scores).to_csv(DEST/"development_errors.csv",index=False)
    pd.DataFrame(effects).to_csv(ROOT/"tables/lag_effects.csv",index=False)
    pd.DataFrame(support).to_csv(DEST/"lag_support.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":len(scores),"lag_terms":len(effects),
     "development_folds":list(FOLDS),"scope":"Actual sampled development. Full-support transfer and association intervals remain separate.",
     "fit":"Linear ridge DLM and penalized product of exposure hinge basis with five lag indicators; independent weather variables and fixed season/year controls.",
     "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    run()
