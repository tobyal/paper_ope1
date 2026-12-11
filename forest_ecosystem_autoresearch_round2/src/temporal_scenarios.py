"""Diagnostic scenarios through an actually trained lawful T2 model."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
import torch

from .common import ROOT, parquet_atomic, provenance, read_json, save_json
from .sequence_models import Data, Forecast, capped_stratified

RUN=ROOT/"runs/sequence/development_T2_gru_dt2_s42_w64"
DEST=ROOT/"runs/G03/temporal_scenario_diagnostics"


def pack(data,pairs):
    per=[data.batch(x,torch.device("cpu"),"age") for x in np.array_split(pairs,max(1,len(pairs)//2048))]
    return tuple(torch.cat([x[i] for x in per]).numpy() for i in range(5))


def hydrologic_profile(a,b,c):
    # Rootzone, layers, humidity/weather and natural mask channels overlap in
    # one joint support distance. Geography and forest context remain factual.
    return np.column_stack([a[:,-1,:20],a[:,-8:,:20].mean(axis=1),a[:,:16,:20].mean(axis=1),
                            b[:,:,:20].mean(axis=1),c[:,:8]])


def forecast(net,a,b,c):
    output=[]
    with torch.no_grad():
        for part in np.array_split(np.arange(len(a)),max(1,int(np.ceil(len(a)/256)))):
            output.append(net(*[torch.from_numpy(np.ascontiguousarray(x[part])).float() for x in (a,b,c)]).numpy())
    return np.concatenate(output)


def main():
    torch.set_num_threads(2)
    DEST.mkdir(parents=True,exist_ok=True)
    assert (RUN/"receipt.json").exists()
    cfg=read_json(RUN/"config.json")
    assert cfg["task"]=="T2" and cfg["history"]==24 and cfg["horizon"]==8
    data=Data("T2",24,8,cfg["fold"],cfg["seed"])
    library=capped_stratified(data.train,data.grid,data.cal,36000,np.random.default_rng(2026))
    check=capped_stratified(data.dev,data.grid,data.cal,4500,np.random.default_rng(2718))
    A,B,C,_,_=pack(data,library)
    a,b,c,target,mask=pack(data,check)
    net=Forecast(cfg["model"],cfg["width"],a.shape[-1],b.shape[-1],c.shape[-1],24,8,"age")
    net.load_state_dict(torch.load(RUN/"best_weights.pt",map_location="cpu",weights_only=True))
    net.eval()
    base=forecast(net,a,b,c)
    again=forecast(net,a.copy(),b.copy(),c.copy())
    np.testing.assert_allclose(again,base,rtol=0,atol=1e-7)
    x=hydrologic_profile(A,B,C);q=hydrologic_profile(a,b,c)
    mu=x.mean(axis=0);sd=np.maximum(x.std(axis=0),.25)
    x=(x-mu)/sd;q=(q-mu)/sd
    tree=cKDTree(x)
    # Joint support rejection threshold calibrated exclusively from observed
    # leave-self-out training neighbours, before querying scenario samples.
    training_nn=tree.query(x,k=2,workers=2)[0][:,1]
    cutoff=float(np.quantile(training_nn,.95))
    baseline_support=tree.query(q,k=1,workers=2)[0]
    starts=library[:,0]%46
    offsets=np.arange(8); train_cal=data.cal[library[:,0,None]+offsets]; query_cal=data.cal[check[:,0,None]+offsets]
    train_width=train_cal[:,:,1:3]-train_cal[:,:,[0]]; query_width=query_cal[:,:,1:3]-query_cal[:,:,[0]]
    original=check[:,0]%46
    training_ends=data.cal[library[:,0]+7,1:3].max(axis=1)
    issue=data.cal[check[:,0],0]
    donor_ids={n:np.full(len(check),-1,int) for n in ("CF1","CF2","CF4")}
    records=[]
    for label in ("CF0","CF1","CF2","CF3","CF4"):
        aa=a.copy();bb=b.copy()
        ok=baseline_support<=cutoff
        reason=np.full(len(check),"query_outside_training_support",dtype="U40")
        distance=np.array(baseline_support)
        if label in donor_ids:
            for i in np.flatnonzero(ok):
                time=(starts==original[i])&(training_ends<=issue[i])
                domain=np.flatnonzero(time)
                domain=domain[(train_width[domain]==query_width[i]).all(axis=(1,2))]
                if len(domain)<5:
                    ok[i]=False;reason[i]="too_few_time_compatible_donors"
                    continue
                loc=data.grid.region.to_numpy()[check[i,1]]
                same_region=data.grid.region.to_numpy()[library[domain,1]]==loc
                domain=domain[same_region]
                if len(domain)<3:
                    ok[i]=False;reason[i]="too_few_same_region_donors"
                    continue
                diff=B[domain,:,0].mean(axis=1)-b[i,:,0].mean()
                change=(np.abs(diff)>=.35)&(np.abs(diff)<1.4) if label=="CF1" else np.abs(diff)<.25
                if label=="CF2":
                    # Match the join boundary before replacing the early raw
                    # recorded history. Only weather/history known by issue.
                    boundary=np.abs(A[domain,15,:5]-a[i,16,:5]).max(axis=1)
                    open_diff=np.abs(A[domain,:16,0].mean(axis=1)-a[i,:16,0].mean())
                    change&=(boundary<.5)&(open_diff>=.25)
                eligible=domain[change]
                if len(eligible)==0:
                    ok[i]=False;reason[i]="no_donor_with_requested_profile"
                    continue
                d=np.linalg.norm(x[eligible]-q[i],axis=1)
                donor=eligible[d.argmin()]
                if label in ("CF1","CF4"):
                    # Use complete internally consistent joint meteorological
                    # and soil sequences. Retain original legal ecological history.
                    aa[i,:,:26]=A[donor,:,:26]
                    bb[i]=B[donor]
                else:
                    # Recorded early weather and ecology are swapped together;
                    # the constructor preserves historical observation masks.
                    aa[i,:16]=A[donor,:16]
                donor_ids[label][i]=donor
            distance=tree.query((hydrologic_profile(aa,bb,c)-mu)/sd,k=1,workers=2)[0]
            fail=ok&(distance>cutoff)
            reason[fail]="modified_sequence_outside_support"
            ok&=~fail
        elif label=="CF3":
            # Only compare two forest outputs where both actually have legal
            # identity/area at issue and at least one co-observed outcome.
            both=(data.area[check[:,0]//46,check[:,1]]>0).all(axis=1)
            both&=(mask[:,:,:2].astype(bool)&mask[:,:,2:].astype(bool)).any(axis=(1,2))
            reason[ok&~both]="no_observed_dual_forest_support"
            ok&=both
        else:
            # CF0 tests identity even when originating context has low support.
            ok[:]=True
        reason[ok]="accepted_diagnostic"
        alt=forecast(net,aa,bb,c)
        diff=(alt-base)*data.target_sd
        if label=="CF3":
            qpf=base[:,:,2:]*data.target_sd[2:]
            qnf=base[:,:,:2]*data.target_sd[:2]
            diff[:,:,2:]=qpf-qnf
            diff[:,:,:2]=np.nan
        diff[~ok]=np.nan
        table=pd.DataFrame({"query_origin":check[:,0],"query_grid_index":check[:,1],"scenario":label,
              "accepted":ok,"reject_reason":reason,"joint_train_distance":distance})
        if label in donor_ids:
            j=donor_ids[label];safe=np.maximum(j,0)
            table["donor_origin"]=np.where(j>=0,library[safe,0],-1)
            table["donor_grid_index"]=np.where(j>=0,library[safe,1],-1)
        records.append(table)
        np.savez_compressed(DEST/f"{label}_diagnostic_trajectories.npz",delta=diff,query=check,
                            observed=np.where(mask.astype(bool),target*data.target_sd,np.nan),
                            baseline=base*data.target_sd,accepted=ok)
        print("G03_TEMPORAL_DIAGNOSTIC",label,int(ok.sum()),len(ok),flush=True)
    joined=pd.concat(records,ignore_index=True)
    parquet_atomic(joined,DEST/"scenario_manifest.parquet")
    counts=joined.groupby(["scenario","reject_reason"],observed=True).size().rename("queries").reset_index()
    counts.to_csv(DEST/"scenario_coverage.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":len(joined),"threshold":cutoff,"training_windows":len(library),
                   "max_repeat_difference":float(np.max(np.abs(base-again))),
                   "scope":"Diagnostic on one development T2 GRU. Further held-out model fitness and uncertainty audits remain. CF3 is observed paired support only.",
                   "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    main()

