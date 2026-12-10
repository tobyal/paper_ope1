"""Weather association checks across transfer arms and identical EVI/GPP slots."""
import datetime as dt

import numpy as np
import pandas as pd

from common import ROOT, PROTOCOL, json_atomic, sha
from extension_context import RUN, DISC, registration

FIELDS=["speed_pp_per_pentad","dry_pentads","first_minimum_percentile","dry_vpd_kpa",
        "dry_temperature_c","dry_precipitation_mm_day","days_since_previous_recovery_capped"]


def matched_proxies():
    cols=["hydro_event_id","metric","forest_type","pre_anomaly","dry_anomaly",
          "pre_valid_slot_bits","dry_valid_slot_bits"]
    result=[]
    for path in sorted((DISC/"ecological_response_events/variant=joint").glob("*.parquet")):
        d=pd.read_parquet(path,columns=cols).dropna(subset=["pre_anomaly","dry_anomaly"])
        d["effect"]=d.dry_anomaly-d.pre_anomaly
        p=d.pivot(index="hydro_event_id",columns=["forest_type","metric"],values=[
            "effect","pre_valid_slot_bits","dry_valid_slot_bits"]).dropna()
        match=np.ones(len(p),bool)
        for phase in ("pre_valid_slot_bits","dry_valid_slot_bits"):
            a=p[phase].to_numpy()
            match &= (a==a[:,[0]]).all(axis=1)
        f=pd.DataFrame({"evi":p["effect","planted","evi"]-p["effect","natural","evi"],
                        "gpp":1000*(p["effect","planted","gpp"]-p["effect","natural","gpp"])})
        result.append(f[match].reset_index())
    return pd.concat(result,ignore_index=True)


def association(f,field,block,standardize_target):
    sub=f.dropna(subset=FIELDS+[field]).copy()
    sub=sub[sub.groupby("grid_id").grid_id.transform("size").ge(2)]
    centered=sub[FIELDS+[field]]-sub.groupby("grid_id")[FIELDS+[field]].transform("mean")
    w=1/sub.groupby("grid_id").grid_id.transform("size").to_numpy()
    x=centered[FIELDS].to_numpy();y=centered[field].to_numpy()
    std=np.sqrt(np.average(x*x,weights=w,axis=0))
    x=x/np.where(std>0,std,1)
    if standardize_target:
        y=y/np.sqrt(np.average(y*y,weights=w))
    matrices=[];vectors=[];amount=[]
    for k in sub.groupby(block,sort=True).indices.values():
        a=x[k];weight=w[k]
        matrices.append(a.T@(weight[:,None]*a));vectors.append(a.T@(weight*y[k]));amount.append(weight.sum())
    A=np.asarray(matrices);b=np.asarray(vectors);n=np.asarray(amount);width=len(FIELDS)
    def solve(W):
        Q=(W@A.reshape(len(A),-1)).reshape(len(W),width,width)+(W@n)[:,None,None]*.03*np.eye(width)
        return np.linalg.solve(Q,(W@b)[:,:,None])[:,:,0]
    coef=solve(np.ones((1,len(n))))[0]
    lo=np.full(width,np.nan);hi=lo.copy()
    if len(n)>=10 and sub.grid_id.nunique()>=100:
        rng=np.random.default_rng(PROTOCOL["seed"])
        lo,hi=np.quantile(solve(rng.multinomial(len(n),np.full(len(n),1/len(n)),size=1500)),[.025,.975],axis=0)
    return pd.DataFrame({"feature":FIELDS,"estimate":coef,"lo95":lo,"hi95":hi,"feature_within_grid_sd":std,
            "events":len(sub),"grids":sub.grid_id.nunique(),"blocks":len(n)})


def main():
    registration()
    assert (RUN/"model_complete.json").exists()
    receipt=RUN/"proxy_addendum.json"
    if not receipt.exists():
        json_atomic(receipt,{"utc":dt.datetime.now(dt.timezone.utc).isoformat(),
           "trigger":"Exploratory negative discovery coefficient for dry-phase temperature after initial model comparisons",
           "plan":"Use paired identical joint slots/forest areas for comparison of standardized EVI and GPP, and repeat within-grid GPP associations on previously opened transfer arms.",
           "not_an_independent_confirmation":True})
    table=RUN/"tables"
    f=pd.read_parquet(table/"model_features.parquet")
    d=matched_proxies().merge(f[f.arm.eq("discovery")],on="hydro_event_id",validate="one_to_one")
    rows=[]
    for block in ("block_2","block_4"):
        for kind in ("evi","gpp"):
            a=association(d,kind,block,True)
            a["sample"]="common_evi_gpp_discovery"
            a["target"]=kind;a["block"]=block;a["unit"]="target SD per predictor within-grid SD"
            rows.append(a)
        for arm,g in f.groupby("arm"):
            a=association(g,"effect",block,False)
            a["sample"]=arm;a["target"]="gpp";a["block"]=block
            a["unit"]="g C m-2 day-1 per predictor within-grid SD"
            rows.append(a)
    result=pd.concat(rows,ignore_index=True)
    result.to_csv(table/"proxy_weather_associations.csv",index=False)
    json_atomic(RUN/"proxy_complete.json",{"status":"PASS","common_proxy_events":len(d),
          "contrasts":len(result),"code_sha256":sha(ROOT/"extension_proxy.py")})
    print("R04_PROXY_COMPLETE",len(d),len(result),flush=True)


if __name__=="__main__":
    main()
