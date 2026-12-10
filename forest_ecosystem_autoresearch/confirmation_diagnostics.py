"""Explain R02 support and the effect of seasonal normalization after unblinding."""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from common import BASE, ROOT, json_atomic, require_frozen, sha
from confirmation_hydro import RUN
from confirmation_report import evaluate


def flow(f):
    eligible=f.both_types_eligible
    counts=[("eligible_calendar_window",len(f)),("both_forest_types_in_prior_map",int(eligible.sum()))]
    for field in ("calendar_slots","qa_time_slots","paired_periods"):
        ok=eligible & f["dry_"+field].ge(2) & f["pre_"+field].ge(2)
        counts.append(("both_phases_"+field,int(ok.sum())))
    assert counts[-1][1]==int(f.effect.notna().sum())
    assert all(x[1]>=y[1] for x,y in zip(counts,counts[1:]))
    return counts


def raw_delta(f, year):
    path=RUN/"eco_cache"/f"future_{year}.npz"
    with np.load(path,allow_pickle=False) as cache:
        rows=pd.Index(cache["ids"]).get_indexer(f.grid_id)
        assert (rows>=0).all()
        raw=cache["values"][0,rows].astype(float)
    data=f.copy()
    slot=np.arange(46,dtype=np.uint64)
    for phase in ("pre","dry"):
        bits=f[phase+"_mask"].to_numpy(np.uint64)[:,None]
        used=((bits>>slot)&1).astype(bool)
        assert np.all(np.isfinite(raw[used]))
        assert np.array_equal(used.sum(axis=1),f[phase+"_paired_periods"])
        diff=raw[:,:,1]-raw[:,:,0]
        data["raw_"+phase]=1000*np.where(used,diff,0).sum(axis=1)/used.sum(axis=1)
    data["raw_change"]=data.raw_dry-data.raw_pre
    data["expected_seasonal_change"]=data.raw_change-data.effect
    return data


def main():
    require_frozen()
    done=json.loads((RUN/"complete.json").read_text())
    assert done["status"]=="PASS"
    parts=sorted((RUN/"tables/events/temporal/median").glob("*.parquet"))
    assert len(parts)==4
    all_rows=[];pairs=[];funnel=[]
    for path in parts:
        x=pd.read_parquet(path)
        year=int(path.stem)
        assert x.year.eq(year).all()
        funnel.extend((year,stage,n) for stage,n in flow(x))
        supported=x[x.effect.notna()]
        pairs.append(raw_delta(supported,year))
        all_rows.append(x)
    events=pd.concat(all_rows,ignore_index=True)
    paired=pd.concat(pairs,ignore_index=True)
    funnel.extend(("all",stage,n) for stage,n in flow(events))
    out=RUN/"tables"; report=RUN/"reports"/"confirmation_diagnostics.md"
    pd.DataFrame(funnel,columns=["year","stage","events"]).to_csv(out/"diagnostic_funnel.csv",index=False)
    comparison=[]
    for name,data in (("paired",paired),("eligible_but_not_paired",
                      events[events.both_types_eligible&events.effect.isna()])):
        for region,f in [("all",data),*data.groupby("region")]:
            comparison.append((name,region,len(f),f.grid_id.nunique(),
                               f.drought_type.eq("FD").mean(),f.dry_pentads.median()))
    columns=["scope","region","events","grids","fd_fraction","median_dry_pentads"]
    pd.DataFrame(comparison,columns=columns).to_csv(out/"diagnostic_selection.csv",index=False)
    # Use only prior CVP 2015 and its overlap with the preceding map.
    stability_columns=["grid_id","natural_historical_stability_fraction",
                       "planted_historical_stability_fraction"]
    attrs=ds.dataset(sorted((BASE/"forest_grid_attributes").rglob("*.parquet")),format="parquet")
    f=attrs.to_table(columns=stability_columns,filter=ds.field("forest_map_year")==2015).to_pandas()
    assert f.grid_id.is_unique
    paired=paired.merge(f,on="grid_id",how="left",validate="many_to_one")
    paired["min_stability"]=paired[stability_columns[1:]].min(axis=1,skipna=False)
    estimates=[]
    for scope,x in [("all",paired),("both_stability_ge_0.8",paired[paired.min_stability.ge(.8)]),
                    ("both_stability_ge_0.95",paired[paired.min_stability.ge(.95)])]:
        for term in ("raw_change","expected_seasonal_change","effect"):
            estimates.append((scope,term,*evaluate(x,term,"block_2")))
    est=pd.DataFrame(estimates,columns=["scope","term","events","grids","blocks","estimate","lo95","hi95"])
    est.to_csv(out/"diagnostic_baseline_decomposition.csv",index=False)
    total=est[est.scope.eq("all")].set_index("term")
    a=total.estimate
    assert abs(a["raw_change"]-a["expected_seasonal_change"]-a["effect"])<1e-6
    n=flow(events)
    chosen=pd.DataFrame(comparison,columns=columns).query("region == 'all'").set_index("scope")
    lines=["# R02 结果诊断", "",
           "此分析在独立检验结果揭晓后开展，范围是时间留出主队列。",
           "", "## 哪些事件可进入比较", "",
           f"符合初始季节和窗口条件的 {n[0][1]:,} 个事件中，{n[1][1]:,} 个满足先期地图的双林型资格，"
           f"{n[2][1]:,} 个在两个阶段各有至少两个时间槽，{n[3][1]:,} 个同时通过两阶段的原生 QA 和时间支持，"
           f"最终 {n[4][1]:,} 个具有成对季节基线。"
           f"双林型合格但未进入主比较的事件，干旱低位阶段中位数是 "
           f"{chosen.loc['eligible_but_not_paired','median_dry_pentads']:.0f} 候；入选事件为 "
           f"{chosen.loc['paired','median_dry_pentads']:.0f} 候。这个差异有助于界定结论适用的事件类型。",
           "", "## 季节参照对结果的影响", "",
           f"在同一批事件和同一批合成期上，原始 GPP 的林型差从旱前到旱中变化 {a['raw_change']:+.5f}。"
           f"历史季节基线预期变化为 {a['expected_seasonal_change']:+.5f}，两者相减为 {a['effect']:+.5f}。"
           "单位为 g C m⁻² day⁻¹。原始变化包含季节性；扣除基线后的主估计仍受历史与测试期可比性的约束。",
           "", "两类森林相对上一期 CVP 的重叠稳定度筛选结果，并列保存在诊断表中。"
           "这些后验分析用于解释观测支持和基线敏感性，不更新 R02 复现判定。",
           "", "建议保留 GPP 差异为待验证候选。若要再次独立确认，应先获得更多有观测支持的年份或独立产品，"
           "登记更适合复合周期的事件设计并区分季节变化与旱中响应。"]
    report.write_text("\n".join(lines)+"\n",encoding="utf-8")
    artifacts=[report,out/"diagnostic_funnel.csv",out/"diagnostic_selection.csv",
               out/"diagnostic_baseline_decomposition.csv"]
    json_atomic(RUN/"diagnostics_complete.json",{"status":"PASS","exploratory_after_unblinding":True,
        "completed_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "evidence":{str(p.relative_to(RUN)):sha(p) for p in artifacts}})
    print("R02_DIAGNOSTICS_COMPLETE",len(paired),flush=True)


if __name__=="__main__":
    main()
