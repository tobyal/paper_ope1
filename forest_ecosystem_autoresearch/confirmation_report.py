"""Analyze R02 once under the registered rule and record support and limits."""
import datetime as dt
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import ROOT, PROTOCOL, json_atomic, require_frozen, sha
from confirmation_hydro import RUN, registration

SPLITS=("temporal","space_calibrated","joint_calibrated")
LABELS={"temporal":"时间留出","space_calibrated":"空间留出（局地校准）",
        "joint_calibrated":"时空联合留出（局地校准）"}
VARIANTS=("median","no2014","joint")
MINIMUM=json.loads((ROOT/"confirmation_protocol.json").read_text())["minimum_effect_g_c_m2_day"]


def evaluate(f, outcome, block):
    f=f.dropna(subset=[outcome])
    gg=f.groupby(["grid_id",block],as_index=False)[outcome].mean()
    clusters=gg.groupby(block)[outcome].agg(["sum","size"])
    est=gg[outcome].mean()
    lo=hi=np.nan
    if len(clusters)>=10 and len(gg)>=100:
        rng=np.random.default_rng(PROTOCOL["seed"])
        draws=rng.integers(0,len(clusters),(3000,len(clusters)))
        bootstrap=clusters["sum"].to_numpy()[draws].sum(axis=1)/clusters["size"].to_numpy()[draws].sum(axis=1)
        lo,hi=np.quantile(bootstrap,[.025,.975])
    return len(f),len(gg),len(clusters),est,lo,hi


def verdict(est,lo,hi):
    if not np.isfinite(hi):
        return "支持不足"
    if hi<=-MINIMUM and est<=-MINIMUM:
        return "负向复现，区间支持预设幅度"
    if hi<0 and est<=-MINIMUM:
        return "负向复现，点估计达预设幅度"
    if hi<0:
        return "同方向，点估计小于预设幅度"
    if lo>0:
        return "方向相反，区间全为正"
    if -MINIMUM<lo and hi<MINIMUM:
        return "区间含零，且排除预设幅度的双向差异"
    return "区间含零，证据不确定"


def render(f, folder):
    focus=f[f.variant.eq("median")&f.block.eq("block_2")&f.stratum.eq("all")&f.outcome.eq("effect")]
    assert focus.split.tolist()==list(SPLITS)
    rows=[]
    for x in focus.itertuples():
        rows.append(f"| {LABELS[x.split]} | {x.events:,} / {x.grids:,} / {x.blocks:,} | "
                    f"{x.estimate:+.5f} | [{x.lo95:+.5f}, {x.hi95:+.5f}] | {verdict(x.estimate,x.lo95,x.hi95)} |")
    control=f[(f.split=="temporal")&(f.block=="block_2")&(f.variant=="median")]
    clean=control[(control.stratum=="clean_pre")&(control.outcome=="effect")].iloc[0]
    pre=control[(control.stratum=="clean_pre")&(control.outcome=="pre_delta")].iloc[0]
    year=control[control.stratum.str.startswith("year:")&control.outcome.eq("effect")]
    four=f[(f.split=="temporal")&(f.variant=="median")&(f.block=="block_4")&
           (f.stratum=="all")&(f.outcome=="effect")].iloc[0]
    variants=f[(f.split=="temporal")&(f.block=="block_2")&(f.stratum=="all")&
               (f.outcome=="effect")&~f.variant.eq("median")]
    sen="、".join(f"{'剔除2014参考年' if r.variant=='no2014' else 'EVI/GPP共同支持'} "
                 f"{r.estimate:+.5f} [{r.lo95:+.5f}, {r.hi95:+.5f}]（{r.events:,}事件）"
                 for r in variants.itertuples())
    all_neg=int(year.estimate.lt(0).sum())
    body=f"""# AutoResearch R02 独立确认

本轮先登记 GPP 方向和筛查门槛，再读取留出数据。主指标是同网格同事件中，人工林减天然林的 GPP 季节异常差从旱前到旱中的变化。单位为 g C m⁻² day⁻¹，并以网格等权汇总。负值表示人工林的异常相对天然林下降更多。筛查门槛为 −{MINIMUM:.2f}，它是基于发现区结果固定的研究优先级参考。

| 比较 | 事件 / 网格 / 2°块 | 估计 | 95% 区间 | 按登记规则判定 |
|---|---:|---:|---:|---|
{chr(10).join(rows)}

主检验使用 2017–2020 年及发现区空间块，季节参考仅使用本地 2003–2014 年。空间留出使用预留块的 2003–2014 年并按目标年留一；联合留出使用预留块的 2017–2020 年及其本地历史参考。时空联合完全独立于发现区的目标选择，空间两组均采用局地历史校准，结果不代表没有局地观测条件的外推。2015–2016 年仅检查接口。

## 对照和适用范围

- 时间主检验的 4° 块区间为 [{four.lo95:+.5f}, {four.hi95:+.5f}]。{len(year)} 个年份中 {all_neg} 个点估计为负，逐年及逐年剔除结果见效应表。区间以空间块重采样为基础，不能代替对更多独立年份的检验。
- 排除旱前窗口与前一干旱重叠后，变化估计为 {clean.estimate:+.5f} [{clean.lo95:+.5f}, {clean.hi95:+.5f}]（{clean.events:,} 事件）；这个子样本的旱前林型差为 {pre.estimate:+.5f} [{pre.lo95:+.5f}, {pre.hi95:+.5f}]。此对照用于检查已有差异和前次干旱的影响。
- 时间留出敏感性结果为 {sen}。共同支持和替代参考改变可用样本，因此需同时解读样本数和区间。
- 每个阶段至少需要两个具有共同日期和充分原生 QA 的合成期。只有旱前、旱中同时足够的事件进入主对比。筛选计数及失去支持的原因分别见 `../tables/enrollment_counts.csv` 和 `../tables/qa_support_flow.csv`。

同网格配对对齐两类森林共享的 ERA5 水文和气象。树种、林龄、管理、土壤、亚网格环境及 GPP 产品计算仍可能解释观测差异。结论只适用于本筛选队列，不能据此判断林型转换会改变干旱响应或恢复速度。没有对 EVI 新增确认假设。
"""
    (folder/"confirmation_report.md").write_text(body,encoding="utf-8")
    fig,ax=plt.subplots(figsize=(7.5,3.1),layout="constrained")
    x=focus.dropna(subset=["lo95","hi95"])
    ax.axvline(0,color="0.4",ls="--");ax.axvline(-MINIMUM,color="#c76a33",ls=":")
    ax.errorbar(x.estimate,np.arange(len(x)),xerr=np.maximum(
        0,np.vstack([x.estimate-x.lo95,x.hi95-x.estimate])),fmt="o",color="#167d7f",capsize=4)
    tags={"temporal":"Temporal (primary)","space_calibrated":"Spatial (locally calibrated)",
          "joint_calibrated":"Joint (locally calibrated)"}
    ax.set_yticks(np.arange(len(x)),[tags[k] for k in x.split]);ax.invert_yaxis()
    ax.set_xlabel("Dry minus pre: PF − NF GPP anomalies (g C m⁻² day⁻¹)")
    ax.set_title("Held-out comparisons · 95% spatial-block bootstrap")
    figures=RUN/"figures";figures.mkdir(exist_ok=True)
    fig.savefig(figures/"gpp_confirmation.png",dpi=180)
    plt.close(fig)


def main():
    require_frozen();registration()
    assert (RUN/"events_ready.json").exists()
    tables=RUN/"tables";reports=RUN/"reports";reports.mkdir(exist_ok=True)
    cohorts=pd.read_parquet(tables/"cohorts.parquet",
       columns=["comparison","enrollment","region","year","hydro_event_id"])
    selection=cohorts.groupby(["comparison","year","region","enrollment"]).size().rename("events").reset_index()
    selection.to_csv(tables/"enrollment_counts.csv",index=False)
    result=[];flow=[]
    cols=["grid_id","block_2","block_4","year","drought_type","dry_pentads","effect","pre_delta","dry_delta",
          "preceding_dry_overlaps_pre_window","dry_support","pre_support"]
    for split in SPLITS:
        for variant in VARIANTS:
            paths=sorted((tables/"events"/split/variant).glob("*.parquet"))
            assert len(paths)==(11 if split=="space_calibrated" and variant=="no2014" else
                                12 if split=="space_calibrated" else 4)
            d=pd.concat([pd.read_parquet(p,columns=cols) for p in paths],ignore_index=True)
            for phase in ("pre","dry"):
                sub=d.groupby(["year",phase+"_support"]).size().rename("events").reset_index()
                sub=sub.rename(columns={phase+"_support":"support"})
                sub["phase"]=phase;sub["split"]=split;sub["variant"]=variant
                flow.append(sub)
            d["dry_only"]=d.dry_delta
            paired=d.dropna(subset=["effect"])
            intro=[("all",paired,"effect"),("all",paired,"dry_delta"),("all",paired,"pre_delta"),
                   ("dry_only",d,"dry_only")]
            clean=paired.loc[~paired.preceding_dry_overlaps_pre_window]
            intro.extend([("clean_pre",clean,"effect"),("clean_pre",clean,"pre_delta"),
                         ("four_dry_pentads",paired[paired.dry_pentads.ge(4)],"effect")])
            intro.extend((kind,f,"effect") for kind,f in paired.groupby("drought_type"))
            if variant=="median":
                for year,y in paired.groupby("year"):
                    intro.append((f"year:{year}",y,"effect"))
                    intro.append((f"omit_year:{year}",paired[paired.year.ne(year)],"effect"))
            for stratum,sample,outcome in intro:
                for block in ("block_2","block_4"):
                    result.append((split,variant,stratum,outcome,block,*evaluate(sample,outcome,block)))
    effects=pd.DataFrame(result,columns=["split","variant","stratum","outcome","block",
                                          "events","grids","blocks","estimate","lo95","hi95"])
    effects.to_csv(tables/"confirmation_effects.csv",index=False)
    pd.concat(flow,ignore_index=True).to_csv(tables/"qa_support_flow.csv",index=False)
    render(effects,reports)
    output=[reports/"confirmation_report.md",tables/"confirmation_effects.csv",
            tables/"qa_support_flow.csv",tables/"enrollment_counts.csv",RUN/"figures/gpp_confirmation.png"]
    json_atomic(RUN/"complete.json",{"status":"PASS","completed_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "protocol_sha256":sha(ROOT/"confirmation_protocol.json"),"report_code_sha256":sha(ROOT/"confirmation_report.py"),
        "evidence":{str(p.relative_to(RUN)):sha(p) for p in output}})
    print("CONFIRMATION_COMPLETE",len(effects),flush=True)


if __name__=="__main__":
    main()
