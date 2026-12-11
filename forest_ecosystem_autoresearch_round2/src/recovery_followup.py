"""Observed fixed follow-up, unknown-outcome bounds and repeated-drought strata."""
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .common import DERIVED, OPENED, ROOT, parquet_atomic, provenance, save_json
from .event_view import RESULT, load_events
from .hydro import END, START

DEST=ROOT/"runs/B06_E03_recovery_and_legacy"
TRAJ=ROOT/"runs/B02/three_anchor_trajectories"
WIDTHS=(16,32,64)
BASE_FIELDS=["hydro_event_id","grid_id","block_2","forest_type","metric","drought_type","dry_32_median_anomaly","dry_32_pair_count"]


def last_period(d):
    keys=["event_id","metric","forest_type"]
    d=d.copy()
    d["gap"]=d.relative_start-d.groupby(keys,observed=True).relative_end.shift()
    return d.groupby(keys,observed=True).agg(
         last_verified_end=("relative_end","max"),first_observed_start=("relative_start","min"),
         observations=("relative_start","size"), largest_internal_gap=("gap","max")).reset_index()


def trajectory_bounds(year,data,ledger):
    path=TRAJ/f"year={year}/trajectories.parquet"
    t=pd.read_parquet(path,columns=["event_id","metric","relative_start","relative_end","anomaly_nf","anomaly_pf"],
                       filters=[("anchor","==","rewetting"),("phase","==","post")])
    signed=t.melt(id_vars=["event_id","metric","relative_start","relative_end"],
                 value_vars=["anomaly_nf","anomaly_pf"],var_name="forest_type",value_name="anomaly")
    signed["forest_type"]=signed.forest_type.map({"anomaly_nf":"natural","anomaly_pf":"planted"})
    signed=signed[signed.anomaly.notna()&signed.relative_start.ge(0)&signed.relative_end.le(64)].copy()
    keys=["event_id","metric","forest_type"]
    signed=signed.sort_values(keys+["relative_start"])
    # A first observed nonnegative composite is an observation endpoint.
    # Missing intervening periods preserve uncertainty about true recovery.
    found=signed[signed.anomaly.ge(0)].drop_duplicates(keys)[keys+["relative_start","relative_end"]]
    found=found.rename(columns={"relative_start":"first_nonnegative_start","relative_end":"first_nonnegative_end"})
    observed=signed.merge(found,on=keys,how="left",validate="many_to_one")
    negative=observed[observed.anomaly.lt(0)&observed.relative_end.le(observed.first_nonnegative_start)]
    prior=negative.groupby(keys,observed=True).relative_end.max().rename("last_prior_negative_end").reset_index()
    follow=last_period(signed)
    fate=data[BASE_FIELDS].rename(columns={"hydro_event_id":"event_id"}).merge(follow,on=keys,how="left",validate="one_to_one")
    fate=fate.merge(found,on=keys,how="left",validate="one_to_one").merge(prior,on=keys,how="left",validate="one_to_one")
    fate=fate.merge(ledger[["event_id","followup_until_next_drought"]],on="event_id",validate="many_to_one")
    fate["observed_followup"]=fate.observations.gt(0)
    fate["has_confirmed_initial_negative"]=fate.dry_32_pair_count.ge(2)&fate.dry_32_median_anomaly.lt(0)
    fate["diagnostic_nonnegative_interval_lo"]=fate.last_prior_negative_end.fillna(0).where(fate.first_nonnegative_end.notna())
    fate["diagnostic_nonnegative_interval_hi"]=fate.first_nonnegative_end
    fate["next_drought_before_64d"]=fate.followup_until_next_drought.lt(64)
    fate["first_observed_nonnegative"]=fate.first_nonnegative_end.notna()
    fate["followup_complete_on_nominal_endpoint"]=fate.last_verified_end.ge(57)&fate.first_observed_start.le(7)&fate.observations.ge(7)&fate.largest_internal_gap.le(1)&~fate.next_drought_before_64d
    fate["unknown_by_64d"]=~fate.first_observed_nonnegative&~fate.followup_complete_on_nominal_endpoint
    return fate


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    ledger=load_events("r01").rename(columns={"hydro_event_id":"event_id"})
    ledger["followup_until_next_drought"]=np.maximum(0,np.r_[START,END[-1]][ledger.next_onset]-END[ledger.stop_idx])
    history_cols=["hydro_event_id","days_since_preceding_observed_low_spell_end","previous_completed_events_365d",
                  "rootzone_prior_365d_deficit_pp_days"]
    history=pd.concat([pd.read_parquet(p,columns=history_cols) for p in sorted((DERIVED/"A05_prior_exposures").glob("bucket=*/exposure.parquet"))],
                       ignore_index=True)
    assert history.hydro_event_id.is_unique
    covered_years=set()
    while len(covered_years)<len(OPENED):
        for year in OPENED:
            paths=RESULT/f"definition=r01/year={year}/events.parquet"
            out=DEST/f"year={year}"
            if (out/"receipt.json").exists():
                covered_years.add(year);continue
            if not (paths.parent/"receipt.json").exists() or not (TRAJ/f"year={year}/summary.csv").exists():
                continue
            meta=[f"post_{n}_{suffix}" for n in WIDTHS for suffix in ("median_anomaly","pair_count","observed_days","covered_horizon_days",
                                                                     "observed_gpp_integral")]
            f=pd.read_parquet(paths,columns=BASE_FIELDS+meta)
            outcome=trajectory_bounds(year,f,ledger[ledger.year.eq(year)])
            joined=f.merge(history,on="hydro_event_id",how="left",validate="many_to_one")
            elapsed=joined.days_since_preceding_observed_low_spell_end
            joined["preceding_interval"]=pd.cut(elapsed,[-1,30,90,180,np.inf],labels=["0-30","31-90","91-180",">180"]).astype(object)
            joined["preceding_interval"]=joined.preceding_interval.fillna("first observable/unknown")
            short=joined[["hydro_event_id","forest_type","metric","preceding_interval",*history_cols[2:],*meta]].copy()
            combined=outcome.merge(short,left_on=["event_id","forest_type","metric"],right_on=["hydro_event_id","forest_type","metric"],
                                   validate="one_to_one")
            parquet_atomic(combined,out/"recovery.parquet")
            groups=["forest_type","metric","drought_type","preceding_interval"]
            counts=[]
            for k,p in combined.groupby(groups,observed=True):
                y=p[p.has_confirmed_initial_negative]
                den=len(y);yes=int(y.first_observed_nonnegative.sum());u=int(y.unknown_by_64d.sum())
                item={"year":year,**dict(zip(groups,k)),"events":len(p),"observed_initial_negative":den,
                   "observed_nonnegative_composite":yes,"unknown_or_truncated":u,
                   "repeat_drought_before_64d":int(y.next_drought_before_64d.sum()),
                   "lower_bound":yes/den if den else np.nan,
                   "upper_bound":(yes+u)/den if den else np.nan}
                for n in WIDTHS:
                    qualified=p[f"post_{n}_pair_count"].ge(1)
                    item[f"post_{n}_observed"]=int(qualified.sum())
                    item[f"post_{n}_mean"]=p[f"post_{n}_median_anomaly"].mean()
                    item[f"post_{n}_observed_days_mean"]=p.loc[qualified,f"post_{n}_observed_days"].mean()
                    item[f"post_{n}_observed_gpp_integral_mean"]=p.loc[qualified,f"post_{n}_observed_gpp_integral"].mean()
                counts.append(item)
            pd.DataFrame(counts).to_csv(out/"bounds.csv",index=False)
            save_json(out/"receipt.json",{"status":"PASS","year":year,"rows":len(combined),
                "initial_negative_class_metrics":int(combined.has_confirmed_initial_negative.sum())})
            covered_years.add(year)
            print("B06_E03_ACTUAL_FOLLOWUP",year,len(combined),flush=True)
        if len(covered_years)<len(OPENED):
            time.sleep(25)
    values=pd.concat([pd.read_csv(DEST/f"year={y}/bounds.csv") for y in OPENED],ignore_index=True)
    values.to_csv(ROOT/"tables/recovery_followup_and_history.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":len(values),
         "scope":"Observed composite support and pessimistic/optimistic nonnegative observation bounds. Similar-dose repeated-event regressions and stricter interval-identification robustness remain separate.",
         "provenance":provenance([Path(__file__)])})
    return


if __name__=="__main__":
    main()


