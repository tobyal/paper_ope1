"""Audit every finished round and assemble the final AutoResearch delivery."""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from common import META, ROOT, SOURCE, json_atomic, require_frozen, sha
from completion_hydro import RUN, R02, register
from confirmation_report import verdict
from extension_context import RUN as R04

PILOT=ROOT/"runs/pilot"
DISC=ROOT/"runs/discovery"
TABLE=RUN/"tables"
REPORT=RUN/"reports"


def write(name,text):
    path=REPORT/name
    path.write_text(text.strip()+"\n",encoding="utf-8")


def audit_rounds():
    for folder in (PILOT,DISC):
        receipt=json.loads((folder/"tables/report_complete.json").read_text())
        assert not receipt["confirmation_outcomes_used"]
        for name,digest in receipt["reports"].items():
            assert sha(folder/"reports"/name)==digest
        follow=json.loads((folder/"tables/post_drought_followup_receipt.json").read_text())
        assert sha(folder/"reports/post_drought_followup.md")==follow["report_sha256"]
    for home,name in [(R02,"complete.json"),(R02,"diagnostics_complete.json"),(R04,"complete.json")]:
        receipt=json.loads((home/name).read_text())
        assert receipt["status"]=="PASS"
        for relative,digest in receipt["evidence"].items():
            assert sha(home/relative)==digest
    for path in (RUN/"hydro_complete.json",RUN/"quiet_complete.json",R02/"outcome_spotcheck.json"):
        assert json.loads(path.read_text())["status"]=="PASS"
    old=pd.read_parquet(R02/"tables/hydro_event_ledger.parquet",
                        columns=["hydro_event_id","year","status","drought_type","stop_idx"])
    new=pd.read_parquet(TABLE/"hydro_events_fixed.parquet",
                        columns=["hydro_event_id","year","status","drought_type","stop_idx"])
    cols=["hydro_event_id","drought_type","stop_idx"]
    def subset(f):
        return f[f.year.between(2004,2013)&f.status.eq("accepted")][cols].sort_values(
            "hydro_event_id").reset_index(drop=True)
    a,b=subset(old),subset(new)
    pd.testing.assert_frame_equal(a,b)
    test_log=(ROOT/"logs/extension_tests.log").read_text()
    assert "Ran 17 tests" in test_log and "OK" in test_log
    return len(b)


def fmt(x, digits=4):
    return "不可估" if not np.isfinite(x) else f"{x:+.{digits}f}"


def interval(r,digits=4):
    return "［"+fmt(r.lo95,digits)+"，"+fmt(r.hi95,digits)+"］"


def effect_rows(frame,axis):
    rows=[]
    for r in frame.itertuples():
        label=getattr(r,axis)
        point=getattr(r,"estimate")
        rows.append(f"| {label} | {r.events:,} | {r.grids:,} | {r.blocks:,} | {fmt(point)} | {interval(r)} |")
    return "\n".join(rows)


def reports(version,bridge):
    hydro=pd.read_csv(TABLE/"hydro_exposure_summary.csv")
    contrast=pd.read_csv(TABLE/"hydro_exposure_contrasts.csv")
    h=hydro[hydro.region.eq("national")&hydro.period.eq("1991–2020")]
    hd=contrast[contrast.metric.eq("frequency_per_five_grid_years")]
    conf=pd.read_csv(R02/"tables/confirmation_effects.csv")
    C=conf[conf.variant.eq("median")&conf.stratum.eq("all")&conf.block.eq("block_2")&conf.outcome.eq("effect")].copy()
    C["label"]=C.split.map({"temporal":"时间留出","space_calibrated":"空间留出",
                           "joint_calibrated":"时空联合留出"})
    temporal=C[C.split.eq("temporal")].iloc[0]
    Q=pd.read_csv(TABLE/"quiet_window_effects.csv")
    q=Q[Q.stratum.eq("all")&Q.block.eq("block_2")].copy()
    q["label"]=q.outcome.map({"target_raw":"干旱窗口的原始变化","control_raw_change":"非干旱窗口的原始变化",
        "event_minus_quiet_change":"干旱窗口减非干旱窗口","effect":"干旱窗口的历史基线校正变化"})
    placebo=q[q.outcome.eq("event_minus_quiet_change")].iloc[0]
    placebo4=Q[(Q.stratum=="all")&(Q.block=="block_4")&(Q.outcome=="event_minus_quiet_change")].iloc[0]
    placebo_clean=Q[(Q.stratum=="clean_pre")&(Q.block=="block_2")&(Q.outcome=="event_minus_quiet_change")].iloc[0]
    models=pd.read_csv(R04/"tables/model_transfer.csv")
    model_t=models[(models.trial=="temporal")&(models.model=="mean")].iloc[0]
    recovery_bounds=pd.read_csv(R04/"tables/recovery_bounds.csv")
    recovery_gpp=recovery_bounds[(recovery_bounds.metric=="gpp")&(recovery_bounds.stratum=="all")].set_index("endpoint")
    definitions=json.loads((R04/"definition_complete.json").read_text())
    selection=json.loads((RUN/"quiet_complete.json").read_text())
    D=pd.read_csv(DISC/"tables/paired_effect_sizes.csv")
    d=D[D.variant.eq("median")&D.stratum.eq("all")&D.block.eq("block_2")&D.endpoint.eq("dry")].copy()
    d["label"]=d.metric.str.upper()
    recovered=pd.read_csv(DISC/"tables/recovery_proxy_censor_counts.csv")
    r=recovered[recovered.variant.eq("median")&~recovered.eco_recovery_status.isin(
      ["not_negative_dry_mean","dry_mean_unavailable"])]
    recovered_count=int(r.loc[r.eco_recovery_status.eq("two_consecutive_nonnegative"),"size"].sum())
    recovery_n=int(r["size"].sum())
    F=pd.read_csv(DISC/"tables/post_drought_followup.csv")
    evi_post=F[(F.metric=="evi")&(F.variant=="median")&(F.stratum=="all_with_dry_and_post")
                &(F.block=="block_2")].iloc[0]
    flow=pd.read_csv(R02/"tables/diagnostic_funnel.csv")
    flow=flow[flow.year.astype(str).eq("all")].set_index("stage").events.to_dict()
    sample_fac=pd.read_csv(R02/"tables/diagnostic_selection.csv")
    paired=sample_fac[(sample_fac.scope=="paired")&(sample_fac.region=="all")].iloc[0]
    excluded=sample_fac[(sample_fac.scope=="eligible_but_not_paired")&(sample_fac.region=="all")].iloc[0]
    hyd_lines=[]
    for x in h.itertuples():
        hyd_lines.append(f"| {x.reference} | {x.forest_type} | {x.drought_type} | "
            f"{x.events_per_five_grid_years:.3f} | {x.mean_duration_days:.2f} | "
            f"{x.mean_hydro_recovery_days:.2f} | {x.mpdd_equal_grid_pct:.3f} | "
            f"{x.mpdd_forest_area_weighted_pct:.3f} |")
    hyd_deltas="；".join(f"{r.reference} {r.drought_type} {fmt(r.pf_minus_nf,3)} "
                        f"{interval(r,3)}" for r in hd.itertuples())
    fd=hd[hd.drought_type.eq("FD")]
    sd=hd[hd.drought_type.eq("SD")]
    def pattern(frame, sign):
        actual=np.sign(frame.pf_minus_nf.to_numpy())
        if np.all(actual==sign):
            return "两套参考期的点估计方向均与母论文一致"
        if np.all(actual==-sign):
            return "两套参考期的点估计方向均与母论文相反"
        return "点估计方向随参考口径而变"
    write("seed_paper_adapted_replication.md",f"""
# 母论文水文统计的全国可比重做

使用全部 31,837 个冻结获取网格，事件统计覆盖 1991–2020 年，1990 年缺严格先期 CVP。固定参考期为 1981–2002 年，历史描述参考期为 1990–2020 年。后者使用同期历史气候，只用于描述统计。ERA5-Land 0–1 m 三层土壤水分、同槽百分位、40→20 发生阈值、5 百分位点/五日强化界限、最少四个五日段及恢复端点沿用登记口径。源区间、强度、短事件、缺测和删失保留在唯一事件表。

| 参考期 | 林型区域 | 类别 | 每五网格年频次 | 平均持续天数 | 平均水分恢复天数 | 等网格 MPDD % | 面积加权 MPDD % |
|---|---|---|---:|---:|---:|---:|---:|
{chr(10).join(hyd_lines)}

人工林区域减天然林区域的频次差及 95% 空间块区间为 {hyd_deltas}。相对母论文报告的人工林区域 FD 更频繁、SD 更少，FD {pattern(fd,1)}，SD {pattern(sd,-1)}。区间是在已观测年份内重采样 2° 空间块得到。报告区域和 5 年区间的明细见汇总表，月 MPDD 使用实际月长和逐日区间交集。历年合并 MPDD 以可用网格日作分母，面积加权版以合格森林面积日作分母。

双林型同时合格网格的等网格汇总逐项一致。林型区域的暴露差反映在森林空间分布及权重条件下所遇到的共享 ERA5 水文状态。同一网格无法由该数据分辨两类森林各自的土壤水分、水力过程或复水。本研究与母论文的观测年份覆盖、地理分区、森林地图筛选及百分位参考存在差别，也缺独立 GLDAS 检验。母论文 Bi-GRU、属性替换、KNN 匹配与 SHAP 未复现。

母论文方法与对照来自 [Yang 等，2.2–2.4 及 3.1 节](https://www.sciopen.com/article/10.1016/j.fecs.2026.100462?issn=2095-6355)。相关生态响应、恢复与分块文献的实际阅读范围见 [R01 水文报告](../../discovery/reports/seed_paper_adapted_replication.md)。

R03 固定参考事件与 R02 在 2004–2013 年的 {bridge:,} 个已接受事件按 ID、类别及截止候逐一一致。统计和图表参见 [水文区间](../tables/hydro_exposure_contrasts.csv)、[全国及分区汇总](../tables/hydro_exposure_summary.csv)、[月度 MPDD](../tables/hydro_mpdd_monthly.csv)和[频次曲线](../figures/national_water_exposure.png)。
""")
    quiet_review=("区间包含零，现有非干旱对照没有清楚区分目标事件与同期季节变化。"
                  if np.isfinite(placebo.lo95) and placebo.lo95<=0<=placebo.hi95
                  else "区间没有覆盖零，仍需考虑年份气候、产品耦合及选样对该事后差异的影响。"
                  if np.isfinite(placebo.lo95) else "共同支持不足以报告空间块区间。")
    write("autoresearch_report.md",f"""
# Forest Ecosystems AutoResearch 最终研究报告

全国冻结数据上的水文暴露重做、生态发现、独立确认和稳健性诊断均已完成。**现有证据支持把 GPP 林型差异保留为候选，尚不支持升格为全国性生态规律。** 证据最清楚的边界是土壤水分暴露与生态观测支持必须分别解释，且观测筛选明显偏向持续较久的事件。

## 1. 全国水文暴露

1991–2020 年、31,837 个网格的两套参考分析已完成。与母论文对照，FD {pattern(fd,1)}，SD {pattern(sd,-1)}。同一网格以相同权重赋给两类森林时，历史暴露相同。全国汇总差反映两类森林所占空间及其权重。同一 ERA5 网格的水文恢复也不代表两个林型分别复水。

见 [母论文可比重做](seed_paper_adapted_replication.md)和[全国水文图](../figures/national_water_exposure.png)。

## 2. 生态发现与独立确认

2003–2014 年发现区的配对旱中异常差如下。EVI 为无量纲，GPP 为 g C m⁻² day⁻¹。效应是人工林减天然林，每个网格等权。

| 指标 | 事件 | 网格 | 2°块 | 估计 | 95% 区间 |
|---|---:|---:|---:|---:|---:|
{effect_rows(d,"label")}

GPP 在发现区显示负向差异。确认时冻结了更具区分力的主问题：旱中林型差是否较同一事件的旱前差继续下降。主检验及两个外推检查如下，单位为 g C m⁻² day⁻¹。

| 确认队列 | 事件 | 网格 | 2°块 | 估计 | 95% 区间 |
|---|---:|---:|---:|---:|---:|
{effect_rows(C,"label")}

主检验按事先登记规则判定为 **{verdict(temporal.estimate,temporal.lo95,temporal.hi95)}**。空间和时空两组采用局地历史校准，区间均包含零。确认集已经完成首次检验，后续对同一数据的分析应按探索记录。

先导的 EVI 旱后线索在全国发现区扩大后减弱：同事件旱后减旱中为 {fmt(evi_post.estimate,5)}，区间 {interval(evi_post,5)}（{evi_post.events:,} 个事件）。发现区的恢复代理在 {recovery_n:,} 个旱中均值为负的事件×林型×指标样本中，有 {recovered_count:,} 个观测到连续两期回到基线。观测缺口或随访结束保留为删失，比例不能当作总体恢复速度。

## 3. 竞争解释的检验

时间留出的初始窗口覆盖 {flow['eligible_calendar_window']:,} 个事件。其中双林型资格通过 {flow['both_forest_types_in_prior_map']:,}，两阶段合成期数达到要求 {flow['both_phases_calendar_slots']:,}，通过两阶段 QA 和时间支持 {flow['both_phases_qa_time_slots']:,}，最终成对可比 {flow['both_phases_paired_periods']:,}。入选事件低水分阶段中位数 {paired.median_dry_pentads:.0f} 候，双林型合格但未入选的事件为 {excluded.median_dry_pentads:.0f} 候。该筛选是明确的适用范围。

补充安慰剂从已打开的 2017–2020 年寻找同网格、同合成期编号、窗口中土壤水分百分位持续高于 20 的其他年份。{selection['target_events']:,} 个目标事件中，{selection['events_with_quiet_candidate']:,} 个有非干旱候选，{selection['matched_events']:,} 个同时通过相同槽位的原生 QA。每个事件先对可用比较年取均值，再以网格等权。

| 比较 | 事件 | 网格 | 2°块 | 估计 | 95% 区间 |
|---|---:|---:|---:|---:|---:|
{effect_rows(q,"label")}

{quiet_review} 采用 4° 块时区间为 {interval(placebo4)}，包含零。剔除旱前与此前干旱重叠的情况后，只余 {placebo_clean.events:,} 个事件，未达到区间的网格支持门槛。其他年份的天气、叶片物候及亚网格状态不能通过日历配对控制。

## 4. 论文引导的机制诊断、模型与恢复

使用更严格的持续强化、6–18 候时长和连续复水规则后，原固定参考期 FD 仅保留 {definitions['strict_fd']:,}/{definitions['accepted_fd']:,} 个。发现区 GPP 估计减弱，时间留出点估计转向且区间含零。该结果说明事件定义对目标总体有实质影响。

同网格较热事件的 GPP 差异在发现区与时间留出方向一致，在空间留出方向相反；共同面积和相同合成期的 EVI/GPP 两个温度区间均含零。MOD17 算法的最低温度与 VPD 输入使产品耦合仍是一项竞争解释。前一历年的损失和火灾对照均保留缺测，时间确认在已知无先期扰动的子样本中依然未获复现。

六种模型在相同样本中比较。给定已发生的水文和天气，季节、地形及非线性条件模型未在三个迁移基准上稳定改善等网格 MAE，时间基准的均值模型 MAE 为 {model_t.mae:.5f} g C m⁻² day⁻¹。R04 比较的是已经打开的迁移基准，既不回写独立确认，也不充当提前预测。实证没有支持训练更复杂模型以开展反事实。

在两类森林都呈负旱中异常的 GPP 事件中，给未知随访结局留出完整可能性后，32 日的林型恢复概率差识别界限为 {100*recovery_gpp.loc['difference_lower','estimate']:+.1f} 至 {100*recovery_gpp.loc['difference_upper','estimate']:+.1f} 个百分点。用旱后降水及是否被重复干旱截断分层后，仍需要更连续的观测来识别恢复。三阶段轨迹保持同一事件队列。

[自主探索报告](../../extension_r04/reports/extension_report.md) · [论文与实验取舍](../../extension_r04/reports/literature_to_experiment.md) · [模型迁移对照](../../extension_r04/figures/model_transfer.png) · [同事件三阶段轨迹](../../extension_r04/figures/event_phase_trajectories.png)

## 5. 下一步科研决策

优先保留「在相同水分暴露下，两类森林的生产力异常是否不同」作为待验证问题。设计下一次独立检验时，先证明拟用数据在较短干旱、旱前和随访各阶段有足够观测，再冻结事件定义、配对窗口、最小效应和分块。EVI 旱后线索不作为当前主线。恢复速度、SIF 混合观测、管理和林龄机制缺乏当前数据能单独识别的支持。

本轮采用透明的事件对照和条件模型基线。没有新增数据源，没有改 QA、冻结范围或观测时间支持。

[独立确认](../../confirmation_r02/reports/confirmation_report.md) · [确认后的诊断](../../confirmation_r02/reports/confirmation_diagnostics.md) · [证据与交付索引](../tables/artifact_index.csv) · [完整发现登记](../tables/finding_registry.csv)
""")
    write("data_readiness_and_cohorts.md",f"""
# 数据与实验队列核查

Stage 1C v1 是唯一主数据版本。权威状态 `{version['status']}`，冻结时间 {version['generated_utc']}。版本文件 SHA-256 为 `{sha(META/'dataset_version.json')}`。注册表、冻结验收、分区和变量字典已核查。原数据及冻结元数据保留于 `{SOURCE}`。本次输出完全写在独立实验根目录。

| 分析 | 数据边界 | 数据支持 |
|---|---|---|
| 全国水文描述 | 1991–2020，全 31,837 网格 | 五日段需完整原生支持，月 MPDD 按真实日期求交集，双资格网格等权水文一致 |
| 生态发现 | 2003–2014，26,112 个发现区网格 | EVI 7,408、GPP 16,303 个配对旱中事件；每项保留实际最早最晚支持和 QA |
| 内部接口 | 2015–2016 | 各 46 期仅查元数据，未将其目标数值用于调参 |
| 独立确认 | 2017–2020 及预留空间块 | 按时间、空间和联合分别报告；地理块保持完整，局地校准用历史数据 |
| 诊断比较 | 已揭盲的 2017–2020 | 主支持队列 {selection['target_events']:,} 个事件，其中 {selection['matched_events']:,} 个可在同网格同槽找到 QA 合格非干旱窗口 |
| 自主探索 | 已揭盲的发现与迁移队列 | 对齐环境、地形和严格先期扰动，测试事件定义、条件重建及恢复删失 |

历史 CVP 严格使用观测年份以前的分类快照。五年地图无法解析次年转换和亚公里身份；D5 按冻结决策未采用。SIF 是粗分辨率的混合观测。Hansen 2021–2025 不在历史模型或资格中。ERA5 土壤水分共享于同网格的两种森林，GPP 是产品速率估计，EVI 是绿度指标。任何生态恢复只定位到观测区间。

R02 与 R03 固定参考事件交叠证据为 {bridge:,} 条。成果包括同一候选的拒绝、删失、双林型资格和支持失败，分阶段产物路径见 [产物索引](../tables/artifact_index.csv)，结果及解释入口见 [最终研究报告](autoresearch_report.md)。
""")


def registries():
    groups=[
      ("R01-00","冻结数据、环境和初始协议","PASS","registration.json; runs/pilot/reports/data_readiness_and_cohorts.md"),
      ("R01-01","首次代码启动","FAILED_FIXED","logs/hydro_pilot.log; logs/hydro_pilot_retry1.log"),
      ("R01-02","代表性真实先导","PASS","runs/pilot/tables/report_complete.json"),
      ("R01-03","全国发现区 EVI/GPP 配对及敏感性","PASS_EXPLORATORY","runs/discovery/tables/report_complete.json"),
      ("R01-04","同事件旱后线索复核","EVI_CLUE_NOT_REPRODUCED","runs/discovery/tables/post_drought_followup_receipt.json"),
      ("R02-00","GPP 确认登记、时间迁移与历史桥接","PASS","runs/confirmation_r02/registration.json; runs/confirmation_r02/hydro_ready.json"),
      ("R02-01","时间、空间及时空联合独立确认","DID_NOT_MEET_CONFIRMATION_RULE","runs/confirmation_r02/complete.json"),
      ("R02-02","观测筛选、季节基线与森林稳定度诊断","PASS_POST_HOC","runs/confirmation_r02/diagnostics_complete.json"),
      ("R03-01","全国历史暴露及双林型资格一致性","PASS_DESCRIPTIVE","runs/completion_r03/hydro_complete.json"),
      ("R03-02","已揭盲的非干旱年份同槽对照","PASS_POST_HOC","runs/completion_r03/quiet_complete.json"),
      ("R04-00","环境和先期扰动特征首次读取","FAILED_FIXED","logs/extension_context.log; logs/extension_context_retry1.log"),
      ("R04-01","同样本条件重建、线性及二次基准","NO_STABLE_TRANSFER_GAIN","runs/extension_r04/tables/model_transfer.csv"),
      ("R04-02","空间迁移温度条件与 EVI/GPP 同槽检验","MIXED_EXPLORATORY","runs/extension_r04/tables/proxy_weather_associations.csv"),
      ("R04-03","严格 FD 规则、旱后恢复删失、三阶段轨迹","DEFINITION_SENSITIVE_RECOVERY_UNIDENTIFIED","runs/extension_r04/reports/extension_report.md"),
      ("R04-04","文献取舍、复现清单与 17 项测试","PASS","runs/extension_r04/reports/literature_to_experiment.md; logs/extension_tests.log"),
      ("R04-05","神经网络、GLDAS、林型 SIF、反事实机制","NOT_RUN_SCOPE","没有稳定模型增益或可验证的外部观测支撑，可选范围见总报告"),
    ]
    registry=pd.DataFrame(groups,columns=["id","experiment","status","evidence_paths_from_experiment_root"])
    registry["dataset_version_sha256"]=sha(META/"dataset_version.json")
    registry.to_csv(TABLE/"experiment_registry.csv",index=False)
    entries=[]
    for name,phase in [("pilot",PILOT),("discovery",DISC)]:
        f=pd.read_csv(phase/"tables/finding_registry.csv")
        f["finding_id"]=name+"-"+f.finding_id
        f["round"]=name
        entries.append(f)
    for relative,name in [(R02/"tables/confirmation_effects.csv","confirmation"),
                          (TABLE/"quiet_window_effects.csv","quiet_window"),
                          (TABLE/"hydro_exposure_contrasts.csv","national_hydrology")]:
        f=pd.read_csv(relative)
        f["round"]=name
        f["finding_id"]=[f"{name}-{i:03d}" for i in range(1,len(f)+1)]
        f["status"]="registered_R02" if name=="confirmation" else "post_unblinding_descriptive"
        f["reproduce"]={"confirmation":"python confirmation_report.py","quiet_window":"python completion_placebo.py",
                        "national_hydrology":"python completion_hydro.py"}[name]
        f["comparison_population"]={"confirmation":"stage-specific reserved blocks/years",
              "quiet_window":"same grid and time slots in already-open temporal arm",
              "national_hydrology":"all eligible complete grid-years in frozen 1991–2020 domain"}[name]
        f["scientific_question"]={"confirmation":"does the registered PF-NF GPP phase change replicate",
               "quiet_window":"can same-grid quiet seasons also show the phase difference",
               "national_hydrology":"how do forest-region exposure distributions differ"}[name]
        f["alternative_explanations"]={"confirmation":"QA selection, baseline, weather, subgrid composition",
              "quiet_window":"seasonal sampling and unequal climate between years",
              "national_hydrology":"regional composition and shared hydro fields"}[name]
        f["sensitivity_channels"]={"confirmation":"joint QA, no2014, prior dry overlap, 4-degree clustering",
              "quiet_window":"clean prior windows, 4-degree clustering and event selection",
              "national_hydrology":"historical vs fixed reference, forest-area weighting, dual eligibility"}[name]
        f["next_discriminating_test"]={"confirmation":"collect new years or an independent ecological product",
              "quiet_window":"check prospective sampling across dry and normal years",
              "national_hydrology":"independent rootzone product with common geographical support"}[name]
        entries.append(f)
    for filename,name,col in [
        ("model_transfer.csv","model_transfer","mae_gain_vs_mean"),
        ("proxy_weather_associations.csv","proxy_weather","estimate"),
        ("strict_definition_gpp.csv","definition_sensitivity","estimate"),
        ("prior_disturbance_sensitivity.csv","prior_disturbance","estimate"),
        ("recovery_bounds.csv","recovery_bounds","estimate"),
        ("recovery_wetness_bounds.csv","recovery_wetness","estimate"),
        ("event_phase_trajectories.csv","event_trajectory","estimate"),
    ]:
        f=pd.read_csv(R04/"tables"/filename)
        f["estimate"]=f[col]
        f["round"]="extension_r04"
        f["finding_id"]=[f"{name}-{i:03d}" for i in range(1,len(f)+1)]
        f["status"]="post_unblinding_exploration"
        f["comparison_population"]="frozen observed complete cases in each reported arm and support stratum"
        f["scientific_question"]=name
        f["reproduce"]=f"runs/extension_r04/tables/{filename}; extension analysis scripts"
        entries.append(f)
    findings=pd.concat(entries,ignore_index=True)
    assert findings.finding_id.is_unique
    findings.to_csv(TABLE/"finding_registry.csv",index=False)
    lines=["# 实验日志与决策记录","","全部命令、输出和源码哈希保存在实验服务器。原始日志入口是实验根目录 "
           "`logs/`。R01 参考、R02 确认以及 R03 补充分析分别登记，避免把看到结果后选择的对比当成预注册。",
           "", "| ID | 尝试 | 状态 | 证据（实验根目录相对路径） |","|---|---|---|---|"]
    lines.extend(f"| {a} | {b} | {c} | `{d}` |" for a,b,c,d in groups)
    lines.extend(["", "原任务说明、完整源码与输入摘要在实验根目录。17 项测试覆盖事件边界、候内时间支持、"
        "基线泄漏、效应判定、旱前与旱中配对、非干旱对照的区间和复合槽。"
        "新增测试核查模型网格权重、持续复水规则和恢复删失。R02 另抽查九个真实事件的 GPP 计算并与落盘结果一致。",
        "", "在实验根目录设置单线程 BLAS 后，依序使用 `launch.py all`，`confirmation_hydro.py`，"
        "`confirmation_gpp.py prepare`，`confirmation_gpp.py outcomes`，`confirmation_report.py`，"
        "`confirmation_diagnostics.py`，`completion_hydro.py` 与 `completion_placebo.py` 复查前三轮。"
        "扩展使用 `extension_context.py`，`extension_analysis.py metrics|recovery|trajectories` 三个模式，"
        "`extension_definition.py`，`extension_proxy.py` 和 `extension_report.py`。"
        "`completion_delivery.py` 根据已有回执重建总报告、登记表及哈希索引。"])
    write("experiment_log.md","\n".join(lines))
    return len(findings)


def artifacts():
    paths=set()
    for run in (PILOT,DISC,R02,RUN,R04):
        for folder in ("reports","tables","figures"):
            paths.update(p for p in (run/folder).rglob("*") if p.is_file() and p.suffix!=".tmp"
                         and p.name!="artifact_index.csv")
        paths.update(p for p in run.glob("*.json") if p.name!="final_receipt.json")
    paths.update(p for p in ROOT.glob("*") if p.is_file() and p.suffix in {".py",".json",".md"})
    paths.update(p for p in (ROOT/"logs").glob("*") if p.is_file() and p.suffix in {".log",".jsonl"}
                 and p.name!="completion_delivery.log")
    records=[]
    for p in sorted(paths):
        records.append({"path":str(p.relative_to(ROOT)),"bytes":p.stat().st_size,"sha256":sha(p),
                        "parquet_rows":pq.ParquetFile(p).metadata.num_rows if p.suffix==".parquet" else None})
    pd.DataFrame(records).to_csv(TABLE/"artifact_index.csv",index=False)
    return records


def main():
    register()
    version=require_frozen()
    REPORT.mkdir(exist_ok=True)
    bridge=audit_rounds()
    reports(version,bridge)
    findings=registries()
    index=artifacts()
    receipt={"status":"AUTORESEARCH_COMPLETE","utc":dt.datetime.now(dt.timezone.utc).isoformat(),
             "frozen_source_unchanged":True,"source_version_sha256":sha(META/"dataset_version.json"),
             "r03_hydro_bridge_events":bridge,"findings_registered":findings,"artifacts_indexed":len(index),
             "artifact_index_sha256":sha(TABLE/"artifact_index.csv"),
             "report_sha256":sha(REPORT/"autoresearch_report.md")}
    json_atomic(RUN/"final_receipt.json",receipt)
    print(json.dumps(receipt),flush=True)


if __name__=="__main__":
    main()
