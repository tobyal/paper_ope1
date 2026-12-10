"""Render reports from verified tables without loading reserved outcomes."""
import argparse
import datetime as dt
import json

import numpy as np
import pandas as pd

from common import ROOT, META, PROTOCOL, require_frozen, sha, json_atomic

LINKS = """- [Yang et al. 2026，原文 §§2.2–2.4、3.1–3.3](https://www.sciopen.com/article/10.1016/j.fecs.2026.100462?issn=2095-6355)，用于水分层口径、干旱识别及 MPDD 定义。原文未细化所有边界情况，采用预登记的明确实现。
- [O & Park 2024，摘要与可访问结果](https://www.nature.com/articles/s43247-024-01247-4)，参考指标不同步及背景水分条件。原研究的指标组合、空间尺度和生长季规则见原文。
- [Ma et al. 2025，期刊摘要](https://onlinelibrary.wiley.com/doi/10.1111/gcb.70055)，参考抵抗与恢复的区分。
- [Pang et al. 2025，摘要与可访问方法](https://www.nature.com/articles/s41467-025-66021-2)，参考季节异常和经营背景的解释，经营林类别与本数据人工林类别不等价。
- [Jiao et al. 2021，期刊摘要](https://onlinelibrary.wiley.com/doi/10.1111/gcb.15788)，参考干旱持续时间、重现及恢复期天气。
- [Roberts et al. 2017，空间分块章节](https://nsojournals.onlinelibrary.wiley.com/doi/10.1111/ecog.02881)，参考有空间依赖时的分块验证，并注意留出块的外推问题。
"""


def write(folder,name,contents):
    (folder/name).write_text(contents.strip()+"\n",encoding="utf-8")


def number(x):
    return "不可估" if not np.isfinite(x) else f"{x:+.5f}"


def table_effect(rows):
    s=["| 指标 | 对比 | 事件 / 网格 / 2°块 | 人工林 − 天然林 | 95% 区间 |",
       "|---|---|---:|---:|---:|"]
    label={"dry":"水分低位阶段","pre_dry_supported":"同一子样本的旱前差",
           "dry_pre_supported":"同一子样本的旱中差","dry_minus_pre":"旱中差减旱前差",
           "dry_post_supported":"可观察旱后的样本在旱中","post_dry_supported":"水分恢复后的差"}
    for r in rows.itertuples():
        s.append(f"| {r.metric.upper()} | {label[r.endpoint]} | {r.events:,} / {r.grids:,} / {r.blocks:,} "
                 f"| {number(r.estimate)} | [{number(r.lo95)}, {number(r.hi95)}] |")
    return "\n".join(s)


def summaries(table, reports, stage):
    effects=pd.read_csv(table/"paired_effect_sizes.csv")
    e=effects[(effects.stratum=="all")&(effects.block=="block_2")]
    base=e[e.variant.eq("median")]
    primary=base[base.endpoint.eq("dry")]
    rows=base[base.endpoint.isin(["dry","pre_dry_supported","dry_pre_supported","dry_minus_pre",
                                  "dry_post_supported","post_dry_supported"])]
    effects["finding_id"]=[f"R01-{i:03d}" for i in range(1,len(effects)+1)]
    effects["scientific_question"]=np.where(effects.endpoint.eq("dry"),
        "同网格同一事件下分林型旱中生态异常的条件差异","事件响应与基线、旱前及旱后的对比")
    effects["comparison_population"]="2003–2014 discovery, strict paired area/QA and phase containment"
    effects["contrast"] = np.where(effects.endpoint.eq("dry_nf"),"natural vs own seasonal baseline",
        np.where(effects.endpoint.eq("dry_pf"),"planted vs own seasonal baseline","planted minus natural"))
    effects["status"]=np.where(effects.blocks.lt(10),"exploratory_insufficient_block_interval",
        np.where((effects.lo95>0)|(effects.hi95<0),"exploratory_nonzero_interval","exploratory_zero_in_interval"))
    effects["alternative_explanations"]="Seasonality, sampled subgrid composition, observations selected by QA, previous events, GPP retrieval coupling"
    effects["sensitivity_channels"]="baseline mean/median; exclude 2014; joint support; strict dry persistence; 4-degree clusters; geographic subsets"
    effects["reproduce"]=f"python summarize.py {stage}"
    effects["next_discriminating_test"]="Register small candidate set and evaluate once on reserved time and spatial blocks with pre-window negative control"
    effects.to_csv(table/"finding_registry.csv",index=False)
    candidate=[]
    for r in primary.itertuples():
        temp=base[(base.metric==r.metric)&(base.endpoint=="dry_minus_pre")].iloc[0]
        var=e[(e.metric==r.metric)&(e.endpoint=="dry")&~e.variant.eq("median")]
        same=int((np.sign(var.estimate)==np.sign(r.estimate)).sum())
        large=effects[(effects.metric==r.metric)&(effects.endpoint=="dry")&(effects.stratum=="all")
                      &(effects.variant=="median")&(effects.block=="block_4")].iloc[0]
        selected=effects[(effects.metric==r.metric)&(effects.variant=="median")&
                         (effects.endpoint=="dry")&(effects.block=="block_2")]
        stable=selected[selected.stratum.str.startswith("exclude_region:")]
        region=selected[selected.stratum.str.startswith("region:")]
        switches=int((np.sign(region.estimate)!=np.sign(r.estimate)).sum())
        effect_labels=("含 0" if r.lo97_5<=0<=r.hi97_5 else "未覆盖 0") if np.isfinite(r.lo97_5) else "不可估"
        placebo=("旱中减旱前的区间含 0" if temp.lo95<=0<=temp.hi95 else "旱中减旱前的区间未覆盖 0") if np.isfinite(temp.lo95) else "旱前对照不足"
        base_significant=np.isfinite(r.lo97_5) and (r.lo97_5>0 or r.hi97_5<0)
        large_support=np.isfinite(large.lo95) and (large.lo95>0 or large.hi95<0)
        place_support=(np.isfinite(temp.lo95) and (temp.lo95>0 or temp.hi95<0)
                       and np.sign(temp.estimate)==np.sign(r.estimate))
        interpretation=("可优先登记并做独立检验，仍需通过选样及旱前差异的检验。"
            if base_significant and large_support and place_support and same==len(var)
            else "现有敏感性检查不足以把该林型差异升格为稳健的特异性干旱响应。")
        candidate.append(
            f"- **{r.metric.upper()}** 的主对比 97.5% 区间为 [{number(r.lo97_5)}, {number(r.hi97_5)}]，"
            f"{effect_labels}。{placebo}。均值基线、移除 2014 年、联合空间支持三类分析中，"
            f"{same}/{len(var)} 项估计与主结果同向。4° 块区间 [{number(large.lo95)}, {number(large.hi95)}]。"
            f"区域点估计 {switches}/{len(region)} 个与总体方向相反，区域区间见表。"
            f"逐区剔除后的点估计范围 {number(stable.estimate.min())} 至 {number(stable.estimate.max())}。{interpretation}")
    agreement=pd.read_csv(table/"cross_metric_agreement.csv")
    j=agreement[agreement.variant.eq("joint")].iloc[0]
    agreement_line=(f"联合面积和相同合成期中，{int(j.same_sign_pairs):,}/{int(j.nonzero_pairs):,} "
                    f"个两指标差值均非零的事件方向一致（{100*j.same_sign_pairs/j.nonzero_pairs:.1f}%）。"
                    if j.nonzero_pairs else "联合面积和相同合成期内没有可用于方向一致性统计的非零配对。")
    rec=pd.read_csv(table/"recovery_proxy_censor_counts.csv")
    for r in rec[rec.variant.eq("median")].itertuples():
        assert r.size>=0
    primary_rec=rec[(rec.variant=="median")&~rec.eco_recovery_status.isin(
        ["not_negative_dry_mean","dry_mean_unavailable"])]
    recovered=int(primary_rec.loc[primary_rec.eco_recovery_status.eq("two_consecutive_nonnegative"),"size"].sum())
    evaluated=int(primary_rec["size"].sum())
    write(reports,"autoresearch_report.md",f"""
# 森林生态 AutoResearch · {"全国发现区" if stage=="discovery" else "真实数据先导"}

本轮估计同一 ERA5 网格、同一次干旱上具备观测支持的人工林与天然林季节异常差。每个网格先对可用事件取平均，再对网格等权平均。事件和地理分层属于探索，时间和空间确认均尚未打开。本报告与机器可读结果由冻结 Stage 1C v1 的真实输入生成。

{table_effect(rows)}

EVI 使用无量纲单位，GPP 使用 g C m⁻² day⁻¹ 的实际合成期速率。负值代表人工林相对本季节基线的异常低于天然林，具体绝对异常见 `dry_pf`、`dry_nf` 两行。分母可能接近零，因此主表用绝对差，不把它换算为比率。区间为 2° 块 bootstrap 百分位区间，两项主对比另列 97.5% 区间。分层是描述性比较，未以显著性筛选。

{chr(10).join(candidate)}

{agreement_line} 两种产品有共享遥感和气候信息。跨指标一致性可用于提出候选问题，其证据不具备独立的地面重复观测。

旱后恢复代理在 {evaluated:,} 个旱中均值为负的“事件 × 林型 × 指标”样本中有 {recovered:,} 个观测到连续两期回到基线，其余按支持中断、重复干旱或随访结束分类删失。以首次 >20 百分位水分五日区间结束后起算，恢复只定位到生态观测区间。完整事件台账保留这些状态。这里不从可观测恢复比例推断总体恢复更快，也不把缺失当作未恢复。

同一事件配对控制共享的网格气象。剩余解释包括亚网格地形与气候、树种组成、管理和林龄、物候及共同支持的选样。土壤水分与 GPP 的环境关系也受产品算法耦合影响。现有结果可指导选择少量验证对比，不能识别林型转换效应。

## 后续确认协议

在接触保留集结果前登记至多两项候选、预期方向和最小效应量。使用 2003–2014 发现区固定季节参考，同槽至少 4 个配对基线年，2015–2016 仅核查接口和支持分布。首次独立验证以 2017–2020 的时间留出为主，另用独立空间块和联合留出报告外推范围。空间留出中的历史阶段可单独拟合季节基线作为局地校准，并与完全无该块历史信息的任务分别记录。冻结事件和观测窗口，排除跨边界窗口，保留旱前对照和 2014 年源修复敏感性；所有分析同时给出网格、空间块及选择流失。正式确认之前需根据实际支持登记可解释的排除范围，不依据结果反复选阈值。

本轮未训练预测、重建或反事实模型，未引入外部新数据。样本支撑与分层效应见 `../tables/paired_regional_support.csv`、`../tables/finding_registry.csv`，复现图见 `../figures/paired_effects.png`。
""")


def report(stage):
    version=require_frozen()
    run=ROOT/"runs"/stage
    table=run/"tables"; reports=run/"reports"
    reports.mkdir(exist_ok=True)
    grid=pd.read_parquet(table/"grid_cohort.parquet")
    hydro=pd.read_parquet(table/"hydro_events.parquet",columns=["status","drought_type","hydro_event_id"])
    cohort=pd.read_parquet(table/"eco_candidate_cohorts.parquet",
                           columns=["cohort_status","followup_truncated_by_repeat","preceding_dry_overlaps_pre_window"])
    flow=pd.read_csv(table/"ecology_observation_flow.csv")
    flow_rows=flow[flow.variant.eq("median")].groupby(["metric","dry_support_status"])["size"].sum()
    hydro_flow=hydro.status.value_counts().to_dict()
    eco_flow=cohort.cohort_status.value_counts().to_dict()
    write(reports,"data_readiness_and_cohorts.md",f"""
# 数据核查和实验队列

Stage 1C 权威状态为 `{version['status']}`，冻结时间 {version['generated_utc']}。验收记录、最终校验清单、空间及林型注册表、原始分区清单、变量字典和区域映射均通过冻结哈希检查。数据路径由 `common.py` 默认指向服务器冻结目录，可用 `FOREST_STAGE1C_ROOT` 指定同版本副本。

正式范围 31,837 个历史获取网格、47,539 个历史林型组合。本运行覆盖 {len(grid):,} 个网格、{grid.block_2.nunique()} 个 2° 空间块、{grid.region.nunique()} 个固定地理报告区。ERA5 五日时段完整性按每年 73 槽核查，测量变量需满足实际窗口天数。生态输入核对每期分组键、严格较早的 CVP 及原始时间支持。只读取 1981–2014 水文和 2003–2014 生态数值作为本实验输入。Parquet 物理文件跨多个空间块，解码时也经过保留区行，按块筛除后，保留区行不用于参考期估计、事件识别、效应统计或调参。

唯一水文事件候选计数 `{hydro_flow}`。生态窗口筛选 `{eco_flow}`。各指标在窗口、原生 QA、森林资格及季节参考上的流失如下。

```
{flow_rows.to_string()}
```

主分析要求两林型均达到冻结的 50% 有效森林面积门槛，在同一合成期内比较。EVI 另用实际像元观测日期上下界，GPP 用原始合成期起止和平均率。旱中 GPP 累计只覆盖观测到的合成期天数。样本以 `hydro_event_id × forest_type` 标识，指标与参考口径另列；没有观测的阶段保留缺测。D5 未采用，SIF 未分林型分析，历史损失 2021–2025 未进入特征或筛选。

图表、样本流和阶段原因均可从 `../tables/` 复核。已知气象缺口、原生产品 QA、源时间语义和地理报告区限制沿用 Stage 1C 的数据质量与限制报告。
""")
    exp=pd.read_csv(table/"hydro_exposure_summary.csv")
    exp=exp[(exp.region=="national")&(exp.period=="all")]
    lines=["| 百分位参考 | 林型区域 | 类型 | 每 5 网格年频次 | 平均天数 | 水分恢复天数 | 等网格 MPDD % | 面积加权 MPDD % |",
           "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in exp.itertuples():
        lines.append(f"| {r.reference} | {r.forest_type} | {r.drought_type} | {r.events_per_five_grid_years:.3f} | "
                     f"{r.duration_days:.2f} | {r.hydro_recovery_days:.2f} | {r.mpdd_equal_grid_pct:.3f} | "
                     f"{r.mpdd_forest_area_weighted_pct:.3f} |")
    write(reports,"seed_paper_adapted_replication.md",f"""
# 母论文水文统计的可比重做

采用相同的 ERA5-Land 0–1 m 三层深度加权五日平均，按本地历年同槽计算百分位。实现从最后一次 >40 到首次 ≤20，恢复为首次 >20，强化速度从 40 到首次局部低值。以 5 个百分位百分点/五日划分 FD/SD，保留所有事件边界及恢复、缺测和无法确定起点的候选。暴露统计用完整网格年及严格先于该年的森林身份，MPDD 按真实日期和月长求交集。五日开始和恢复两个端点的实现见协议及测试，月 MPDD 的区段含开始候、排除恢复候。无可判定类别的候选不计入已识别事件日，频次及 MPDD 只表征本识别口径。

观测统计覆盖 **1991–2014**，参考分别为 1981–2002 与 1990–2014。1990 年缺严格先期地图，2015–2020 留作独立生态工作。空间采用固定地理区和发现区，完整的 1990–2024、原论文气候区、跨全期不转换筛选和 GLDAS 检验未重做。下表为所用发现区域总体汇总，林型类别允许同一网格同时满足资格，所以同一水文事件可能对两类空间分布的汇总均有贡献。

{chr(10).join(lines)}

原论文报告人工林所在区域 FD 较频繁、SD 较少。本表可检查频次方向如何随参考期、权重及地区变化。需要区分林型区域暴露与同网格水分机制。原论文的 Bi-GRU、属性替换、KNN 匹配与 SHAP 未做，本轮以真实同事件生态差异为主。

## 实际查阅范围

{LINKS}
""")
    commands=[
      ("R01-00","权限、冻结完整性与协议登记","PASS","registration.json; split_registry.parquet"),
      ("R01-01","首次试跑","失败，区域映射残留旧函数调用，科学计算前退出","logs/hydro_pilot.log"),
      ("R01-02","区域映射修复和水文候提取","PASS","logs/hydro_pilot_retry1.log; hydro_events.parquet"),
      ("R01-03","真实配对基线与 QA 样本流","PASS","ecology_observation_flow.csv; ecological_response_events/"),
      ("R01-04","区域、替代参考、2014 年剔除及空间区间","PASS","paired_effect_sizes.csv; finding_registry.csv"),
      ("R01-05","独立时空确认","RESERVED","split_registry.parquet; protocol.json"),
      ("R01-06","模型训练、GLDAS、SIF 分林型","NOT_RUN","本轮优先保留低成本观测证据"),
    ]
    registry=pd.DataFrame(commands,columns=["id","experiment","status","evidence"])
    registry["stage"]=stage
    registry["seed"]=PROTOCOL["seed"]
    registry["dataset_version_sha256"]=sha(META/"dataset_version.json")
    registry["protocol_sha256"]=sha(ROOT/"protocol.json")
    registry.to_csv(table/"experiment_registry.csv",index=False)
    info=["# 实验日志", "",f"运行阶段 `{stage}`，随机种子 {PROTOCOL['seed']}。",
          "", "逐进程命令、资源、代码 SHA-256、数据版本、时间及退出码记录于 `../../../logs/*_attempts.jsonl`。"
          "先导使用预登记哈希选取的空间块，先验证真实数据关系和程序。区域映射旧调用在任何先导结果产出前修复。"
          "随后按固定协议扩大到全国发现区，保留空间及时间确认集。", ""]
    info.extend(f"- {code} {name} · {status} · `{path}`" for code,name,status,path in commands)
    info.extend(["","复现入口为 `python -u launch.py all`。正式冻结数据为只读输入。"])
    write(reports,"experiment_log.md","\n".join(info))
    summaries(table,reports,stage)
    json_atomic(table/"report_complete.json",{"generated_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "stage":stage,"reports":{p.name:sha(p) for p in reports.glob("*.md")},"confirmation_outcomes_used":False})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["pilot","discovery"])
    report(parser.parse_args().stage)
