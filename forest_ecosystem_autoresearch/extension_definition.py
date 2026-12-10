"""One-factor sensitivity to stricter documented flash-drought criteria."""
import datetime as dt
import json

import numpy as np
import pandas as pd

from common import ROOT,grids,json_atomic,parquet_atomic,sha
from completion_hydro import RUN as CLOSE, R02
from confirmation_hydro import START
from confirmation_report import evaluate
from extension_context import RUN,targets,registration


def strict_flags(frame,p,grid_rows):
    on=frame.onset_idx.to_numpy()
    cross=frame.dry_idx.to_numpy()
    stop=frame.stop_idx.to_numpy()
    delay=cross-on
    assert (delay>0).all()
    onset_speed=(p[grid_rows,on]-p[grid_rows,cross])/delay
    checks=(delay<=5)&(onset_speed>=10)&((stop-on)>=6)&((stop-on)<=18)&(stop+1<p.shape[1])
    declines=np.ones(len(frame),bool)
    for step in range(5):
        j=np.minimum(on+step,p.shape[1]-2)
        declines &= (step>=delay)|(p[grid_rows,j+1]<p[grid_rows,j])
    r0=p[grid_rows,np.minimum(stop,p.shape[1]-1)]
    r1=p[grid_rows,np.minimum(stop+1,p.shape[1]-1)]
    return checks&declines&(r0>20)&(r1>20)


def main():
    registration()
    plan=RUN/"definition_addendum.json"
    if not plan.exists():
        json_atomic(plan,{"utc":dt.datetime.now(dt.timezone.utc).isoformat(),
           "code_sha256":sha(ROOT/"extension_definition.py"),
           "criterion":"Conservative subset of original FD: strict decline to <=20 within <=5 pentads, actual first crossing slope >=10 pp per pentad, 6-18 pentads onset-to-recovery, >20 again in the next recovery pentad.",
           "scope":"O & Park inspired, retains frozen R01 0-1 m midrank climatology and original segmentation; not an O & Park reimplementation.",
           "previous_R02_outcomes_opened":True})
    fields=["hydro_event_id","grid_id","year","region","block_2","onset_idx","dry_idx","stop_idx",
            "status","drought_type"]
    source=CLOSE/"tables/hydro_events_fixed.parquet"
    f=pd.read_parquet(source,columns=fields,filters=[("status","=","accepted"),("drought_type","=","FD")])
    grid=grids("all")
    p=np.load(CLOSE/"fixed_ranks_through_2020.npy",mmap_mode="r",allow_pickle=False)
    row=pd.Index(grid.grid_id).get_indexer(f.grid_id)
    assert (row>=0).all() and p.shape==(len(grid),len(START))
    mask=np.zeros(len(f),bool)
    for start in range(0,len(f),65536):
        sl=slice(start,start+65536)
        mask[sl]=strict_flags(f.iloc[sl],p,row[sl])
    f["passes_strict_variant"]=mask
    counts=f.groupby(["region","year"]).passes_strict_variant.agg(["size","sum"]).reset_index()
    table=RUN/"tables";table.mkdir(exist_ok=True)
    counts.rename(columns={"sum":"strict_events","size":"original_fd_events"}).to_csv(
        table/"strict_definition_coverage.csv",index=False)
    joined=targets().merge(f[["hydro_event_id","grid_id","block_2","passes_strict_variant"]],
                           on="hydro_event_id",validate="one_to_one")
    rows=[]
    for split,g in joined.groupby("arm"):
        for name,z in [("original_fd",g),("strict_subset",g[g.passes_strict_variant])]:
            rows.append((split,name,*evaluate(z,"effect","block_2")))
    pd.DataFrame(rows,columns=["arm","definition","events","grids","blocks","estimate","lo95","hi95"]).to_csv(
        table/"strict_definition_gpp.csv",index=False)
    parquet_atomic(f[f.passes_strict_variant],table/"strict_fd_events.parquet")
    json_atomic(RUN/"definition_complete.json",{"status":"PASS","accepted_fd":len(f),
          "strict_fd":int(mask.sum()),"definition_sha256":sha(plan)})
    print("R04_STRICT_DEFINITION_COMPLETE",len(f),int(mask.sum()),flush=True)


if __name__=="__main__":
    main()
