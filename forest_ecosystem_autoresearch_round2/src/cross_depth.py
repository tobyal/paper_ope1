"""Cross-depth correspondence and percentile exposure comparison."""
from pathlib import Path

import numpy as np
import pandas as pd

from .common import CFG, PRIOR, ROOT, parquet_atomic, provenance, save_json, split_registry
from .hydro import START, V1, WIDTH

DEST=ROOT/"runs/A03/continuous_exposure_cross_layer"
LAYERS=("layer1","layer2","layer3","shallow_0_28cm")


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    grd=split_registry()
    cols=["status","grid_id","hydro_event_id","region","year","dry_idx","first_minimum_idx","drought_type"]
    root_columns=["minimum_idx" if k=="first_minimum_idx" else k for k in cols]
    root=pd.read_parquet(PRIOR/"runs/completion_r03/tables/hydro_events_fixed.parquet",columns=root_columns)
    root=root.rename(columns={"minimum_idx":"first_minimum_idx"})
    root=root[root.status.eq("accepted")].drop(columns="status").sort_values("dry_idx",kind="stable")
    root["low_day"]=START[root.dry_idx]
    assert root.hydro_event_id.is_unique
    r=CFG["water"]["reference_fixed"]
    rootrank=np.load(V1/f"ranks/rootzone_{r[0]}_{r[1]}.npy",mmap_mode="r")
    coverage=[];cross=[]
    for layer in LAYERS:
        p=V1/"events"/f"{layer}_r01.parquet"
        d=pd.read_parquet(p,columns=cols)
        d=d[d.status.eq("accepted")].sort_values("dry_idx",kind="stable")
        d=d[["grid_id","hydro_event_id","dry_idx","first_minimum_idx","drought_type"]].rename(columns={
            "hydro_event_id":"matched_event_id","dry_idx":"matched_low_idx",
            "first_minimum_idx":"matched_first_minimum_idx","drought_type":"matched_class"})
        d["matched_low_idx"]=d.matched_low_idx.astype(root.dry_idx.dtype)
        j=pd.merge_asof(root,d,left_on="dry_idx",right_on="matched_low_idx",by="grid_id",direction="nearest",tolerance=4)
        matched=j.matched_low_idx.notna()
        exact=np.maximum(j.matched_low_idx.fillna(0).to_numpy(int),0)
        delta=START[exact]-START[j.dry_idx]
        j["date_lag_days"]=np.where(matched,delta,np.nan)
        j["same_class"]=j.matched_class.eq(j.drought_type)&matched
        parquet_atomic(j,DEST/f"{layer}_crosswalk.parquet")
        j["match"]=matched
        x=j.groupby(["region","drought_type","year"],observed=True).agg(
            events=("hydro_event_id","size"),nearby_depth_event=("match","sum"),
            same_class=("same_class","sum"),mean_lag_days=("date_lag_days","mean"),
            median_lag_days=("date_lag_days","median")).reset_index()
        cross.append(x.assign(layer=layer))
        rank=np.load(V1/f"ranks/{layer}_{r[0]}_{r[1]}.npy",mmap_mode="r")
        for year in range(1991,2021):
            i=year-1981
            width=WIDTH[i*73:(i+1)*73]
            b=rank[:,i,:];a=rootrank[:,i,:]
            for scope in ["national",*sorted(grd.region.unique())]:
                reg=np.ones(len(grd),bool) if scope=="national" else grd.region.eq(scope).to_numpy()
                exposed=np.isfinite(a)&np.isfinite(b)&reg[:,None]
                if not exposed.any():
                    continue
                s,t=a[exposed],b[exposed]
                w=np.broadcast_to(width,a.shape)[exposed]
                low_a=s<=20;low_b=t<=20
                coverage.append({"layer":layer,"year":year,"area":scope,"paired_grid_pentads":len(s),
                   "grids":int(exposed.any(axis=1).sum()),"percentile_pearson":float(np.corrcoef(s,t)[0,1]),
                   "same_low_state_pct":100*np.average(low_a==low_b,weights=w),
                   "root_low_grid_days":int(w[low_a].sum()),"depth_low_grid_days":int(w[low_b].sum()),
                   "overlap_low_grid_days":int(w[low_a&low_b].sum()),
                   "depth_minus_root_deficit_pp":float(np.average(np.maximum(20-t,0)-np.maximum(20-s,0),weights=w))})
        print("A03_CROSS_LAYER_REAL",layer,len(j),int(matched.sum()),flush=True)
    pd.concat(cross,ignore_index=True).to_csv(DEST/"event_crosslayer_lags.csv",index=False)
    pd.DataFrame(coverage).to_csv(DEST/"continuous_coverage_and_deficit.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":len(coverage),"crosswalks":len(LAYERS),
       "match":"Nearest accepted low crossing in the same grid within four native pentads; ties choose earlier, nonunique donor reuse explicit.",
       "continuous_scope":"1991–2020, pairwise finite ranks at actual pentads; state agreement and deficit weighted by actual pentad days.",
       "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    main()


