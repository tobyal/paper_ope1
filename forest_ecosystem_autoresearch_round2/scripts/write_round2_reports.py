"""Publish Chinese chapter reports and an honest completion audit from actual evidence."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import re
import subprocess
import sys

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import ROOT,META,now,read_json,save_json,sha,verify_frozen

RES=ROOT/"runs"
REPORTS=ROOT/"reports"
TS=ROOT/"tables"


def data(p):
    if p.is_file():
        return pd.read_csv(p, low_memory=False)
    return pd.DataFrame()


def number(x):
    if pd.isna(x):
        return "缺测"
    if isinstance(x,(int,np.integer)):
        return f"{x:,}"
    if isinstance(x,(float,np.floating)):
        return f"{x:,.5g}"
    return str(x).replace("|","／").replace("\n"," ")


def md_table(frame, fields, headings=None,limit=12):
    if frame.empty or any(x not in frame for x in fields):
        return "结果表仍在核验。"
    headings=headings or fields
    t=["| "+" | ".join(headings)+" | ","| "+" | ".join("---" for _ in fields)+" | "]
    t+=["| "+" | ".join(number(x) for x in row)+" | " for row in frame[fields].head(limit).itertuples(index=False,name=None)]
    return "\n".join(t)


def report(path,title,body):
    p=REPORTS/path
    tmp=p.with_suffix(".tmp")
    tmp.write_text(f"# {title}\n\n{body.rstrip()}\n",encoding="utf-8")
    tmp.replace(p)
    return p


def sections(states):
    counts=pd.DataFrame(states).groupby("section").state.value_counts().unstack(fill_value=0)
    def slate(k):
        c=counts.loc[k].to_dict()
        good=sum(c.get(n,0) for n in ("EXECUTED","EXECUTED_NULL"))
        total=sum(c.values())
        return f"本环节已核验 **{good}/{total}** 项。"
    rec=read_json(RES/"P2/V2_EVENT/receipt.json")
    definition=data(TS/"hydro_definition_comparison.csv")
    effect=data(RES/"A06/background_standardized/standardized_effects.csv")
    report("01_hydrology_verified.md","A 全国水文风险",f"""
{slate("A")} V2 事件视图包含 {rec['rows']:,} 条合法森林、指标及事件定义记录，共 {rec['partitions']} 个年度分区。A 的母论文对照分别按规则、时间参考、面积权重和林型地理分布审查。各林型共用同一水文网格，跨网格差值的解释限于空间分布条件下的暴露差异。

{md_table(effect,["drought_type","dominance","metric","common_cells","sum_minimum_grid_years","PF_minus_NF"],["事件","优势林型阈值","指标","共同分层","共同网格年","人工林减天然林"])}

连续剂量的原始单位为百分位点或百分位点日，MPDD 差的单位为百分点。复水与低位边界各自保留。历史标准化使用研究期之前的 1981–1990 水分和降雨，分层权重取两类森林较小的网格年数。[基准与母论文可比性](../runs/A01/paper_differences/method_comparability.csv) · [事件重合表](../tables/hydro_definition_comparison.csv) · [历史标准化](../runs/A06/background_standardized/standardized_effects.csv)
""")
    joint=data(RES/"observation_resume/B05_native_date_and_metric/coverage.csv")
    if not joint.empty:
        joint=joint[joint.source.eq("joint")]
    rr=data(TS/"recovery_followup_and_history.csv")
    q=(rr.groupby(["metric","drought_type"],observed=True)[["observed_initial_negative","observed_nonnegative_composite","unknown_or_truncated"]].sum().reset_index()
       if len(rr) else pd.DataFrame())
    if len(q):
        q["lower"]=q.observed_nonnegative_composite/q.observed_initial_negative
        q["upper"]=(q.observed_nonnegative_composite+q.unknown_or_truncated)/q.observed_initial_negative
    report("02_ecological_response.md","B 冻结生态响应",f"""
{slate("B")} 三种季节基线在共同支持上复核。剔除同期确认干旱后再次拟合留年基线，给出自然覆盖和共同覆盖。三锚点为强化起始、首次低位和水文复水，按 8 日相对箱展示，固定队列的六个中心箱与可用队列分开。

{md_table(joint,["year","either_metric_n","both_n","both_native_date_n"],["年","任一指标有效","两指标均有效","日期支持确认"],8)}

## 首次可见非负异常的界限

{md_table(q,["metric","drought_type","observed_initial_negative","lower","upper"],["指标","事件","起始负异常数","下界","上界"])}

GPP 累积只使用实际有观测的日期。重复干旱截断及无法判断恢复的个例保留。SIF 辅助产品的空间混合尺度使其适用于共同网格方向核查。 [三锚点](../tables/event_trajectory_time_bins.csv) · [窗口终点](../tables/event_endpoint_comparison.csv) · [恢复表](../tables/recovery_followup_and_history.csv)
""")
    c=data(RES/"cross_grid_hydro/hydro_estimates.csv")
    if len(c):
        c=c[c.scope.eq(.8)]
    c03=data(RES/"C03_D01_panel_associations/fixed_effects.csv")
    if len(c03):
        c03=c03[(c03.weight=="equal_grid")&(c03.term=="water_per_10pp")]
    report("03_fair_comparisons.md","C 同网格及跨网格比较",f"""
{slate("C")} 同网格分析使用相同事件键或合成日期。跨网格 KNN 使用既定距离、海拔和协变量卡尺，另输出可重复供体、有效样本量和失配。倾向分数来自互相隔离的空间块，按交叉拟合获得重叠权重。

{md_table(c,["method","outcome","difference_pp","lower","upper","n"],["方法","终点","差值百分点","区间下限","区间上限","网格样本"])}

{md_table(c03,["metric","cohort","coefficient","lo_95","hi_95","grids","blocks"],["指标","总体","水分每 10 百分位效应","下限","上限","网格","空间块"])}

同网格配对、优势林型地理对照、固定效应和重叠样本分别对应不同估计总体。[匹配平衡](../tables/matched_balance.csv) · [生态剂量匹配](../runs/C02/ecology_matched_exposure/paired_ecological_estimates.csv) · [固定效应](../runs/C03_D01_panel_associations/fixed_effects.csv) · [生态重叠权重](../runs/condition_resume/C04_ecological_overlap/results.csv)
""")
    d=data(RES/"review_round2/forest_interaction_terms.csv")
    dr=data(RES/"review_round2/tree_residual_by_region.csv")
    if len(dr):dr=dr[dr.region.eq("all")]
    report("04_heterogeneity.md","D 异质性和响应曲线",f"""
{slate("D")} 事件和面板采用实际连续暴露、样条与加性模型，比较随机森林及 XGBoost。相同时空测试角色带有可复核的真实标签与误差。森林类型的交互项使用独立的拟合系数和可比暴露分箱，低支持的分层保留覆盖说明。

{md_table(d,["benchmark","outcome","term","weight","shared_bins_ge100_grids"],["任务","终点","交互","系数","共同支持箱"])}

{md_table(dr,["benchmark","metric","split","model","mae","grids","blocks_2"],["任务","终点","检验","模型","MAE","网格","2° 块"],8)}

[响应曲线](../tables/response_curves.csv) · [森林交互](../runs/review_round2/forest_interaction_terms.csv) · [条件残差](../runs/review_round2/tree_residual_by_region.csv)
""")
    e=data(RES/"lag_placebo_resume/E04_lag_transfer/results.csv")
    if len(e):e=e[(e.target.eq("PF−NF"))&e.model.eq("nonlinear cross-basis")]
    p=data(RES/"condition_resume/E03_matched_current_dose/results.csv")
    if len(p):
        p=p[(p.split.eq("development"))&(p.endpoint.eq("post_32"))&(p["type"].eq("FD"))]
    report("05_temporal_history.md","E 动态历史和重复干旱",f"""
{slate("E")} 水文历史按实际日期积分，生态合成观测需在各起报时点前结束。线性和非线性滞后基底在开发折拟合，随后仅用冻结模型在已打开的时空角色评价。

{md_table(e,["metric","role","mae","natural_exposure_coverage","effect","lo_2","hi_2"],["指标","检验角色","MAE","历史覆盖","相对零异常的绝对误差差","下限","上限"])}

{md_table(p,["metric","dose","age_group","effect","lo_2","hi_2","grids"],["指标","剂量区间","距前次间隔","复水后配对异常","下限","上限","网格"],8)}

此处的时序关联随支持和模型而变。实际前次干旱间隔、积累剂量、前期火灾和损失，以及无可靠历史的记录分别保存。[滞后表](../tables/lag_effects.csv) · [同剂量重复干旱](../runs/condition_resume/E03_matched_current_dose/results.csv) · [迁移检验](../runs/lag_placebo_resume/E04_lag_transfer/results.csv)
""")
    full=data(TS/"model_metrics.csv")
    if len(full) and {"task","lead","region","weighting","role","target"}<=set(full):
        sub=full[(full.task.isin(["T2","T3"]))&(full.lead.eq(1))&(full.region.eq("all"))&
          (full.weighting.eq("equal_grid"))&(full.role.eq("joint_local_calibration"))&(full.target.eq("GPP_PF_minus_NF"))]
        sub=sub.sort_values(["task","mae"]).groupby("task",observed=True).head(4)
        sub=sub.assign(target_rows=sub.target_rows.astype("Int64"))
    else:sub=pd.DataFrame()
    moirai=RES/"F09/Moirai_legal_interface_and_real_inference"
    pretrained=data(moirai/"metrics.csv")
    if len(pretrained):
        pretrained=pretrained[pretrained.target.isin(["EVI_NF","GPP_NF"]) & pretrained.lead.eq(1)]
    report("06_model_evaluation.md","F 真实模型与公平基准",f"""
{slate("F")} T1 比较事件终点。T2 使用已发生的天气重建生态，T3 仅用起报日前输入和合法日历做提前预测。T4 使用水文风险代理目标，排除用于构造目标的土壤水分标签。统一评估比较使用各项共同支持的物理单位。

{md_table(sub,["task","model","target","mae","rmse","r2","target_rows"],["任务","模型","同槽终点","MAE","RMSE","R²","有效样本"])}

此表是联合迁移中合法局地历史输入的代表性单步差值。全模型、各时间步、等网格和历史森林面积权重、自然覆盖及空间区间均以机器可读表为准。基础模型结果来自真实原始权重推理，预训练重叠无法独立核实。[完整模型指标](../tables/model_metrics.csv) · [消融](../tables/model_ablation.csv) · [逐年和分层误差](../runs/F_stratified/) · [树模型学习曲线](../tables/model_learning_curves.csv) · [训练资源](../tables/model_training_resources.csv)

Moirai 官方权重在 {read_json(moirai/"receipt.json")["query_windows"]:,} 个实际 T2 开发窗口进行了推理。以下为同样本的单步天然林目标。该子域的早期持久性基线误差较低，结果仍受代表性和预训练重叠未知限制。[Moirai 运行与逐样本输出](../runs/F09/Moirai_legal_interface_and_real_inference/receipt.json) · [模型和基线同样本表](../runs/F09/Moirai_legal_interface_and_real_inference/metrics.csv)

{md_table(pretrained,["target","family","target_rows","mae"],["目标","模型","共同样本","MAE"])}
""")
    s=data(TS/"scenario_manifest.csv")
    report("07_explanation_and_controls.md","G 解释、情景和负对照",f"""
{slate("G")} 先检查联合训练支持、原条件重复推理和供体时点。两类模型共享接受与拒绝记录。CF3 限定同网格真实可配对林型，拒绝简单更换林型标签的解释。

{md_table(s,["scenario","final_reason","n"],["情景","判定","数量"],18)}

观测部分用跨网格及同网格交叉拟合。模型归因和条件响应面报告输入扰动后的预测，依据仍是统计模型。GPP 与温度/VPD 的关联同样可能受 MOD17 算法耦合影响。 [情景覆盖](../tables/scenario_manifest.csv) · [原条件与拒绝台账](../runs/G_resume/tree_and_sequence_scenarios/scenario_manifest.parquet) · [观测与模型反例](../runs/review_round2/observation_model_counterexamples.csv)
""")
    h=data(TS/"robustness_matrix.csv")
    p=RES/"review_round2/candidate_selection.json"
    q=read_json(p) if p.exists() else {}
    report("08_robustness.md","H 稳健性和确认边界",f"""
{slate("H")} 2014 年份分别在训练、参考期和评价中改变角色。比较更换事件定义、参考期、浅层土壤、时间窗口及季节基线后的共同样本和自然总体。空间 2° 与 4° 的区间、逐年和逐区域剔除及按家族的 BH 调整均保持分开。

稳健性表当前有 {len(h):,} 条结果。2015–2016 的原拟确认目标保持封存。基于当前证据，没有新独立目标完成可确认推断。外部年份或独立产品的后续验证按事前登记、冻结指标和单次检验协议执行。候选登记状态为 {q.get('status','核验中')}。

[稳健性表](../tables/robustness_matrix.csv) · [证据分级](../runs/review_round2/candidate_evidence.csv) · [确认替代协议](../runs/review_round2/confirmation_replacement.json)
""")


HANDOFF=[
    "00_data_and_protocol.md","01_hydrology_verified.md","02_ecological_response.md","03_fair_comparisons.md",
    "04_heterogeneity.md","05_temporal_history.md","06_model_evaluation.md","07_explanation_and_controls.md","08_robustness.md"
]


def main_evidence():
    effect=data(RES/"observation_resume/H03_observed_cluster_leaveout/results.csv")
    select=effect[effect.dimension.eq("2014") & effect.removed.isin(["all","exclude_2014"])]
    effect_table=md_table(select,["metric","min_periods","removed","effect","lo_2","hi_2","grids"],
                          ["指标","最少原生期","样本","人工林减天然林","95% 下限","95% 上限","网格数"])
    subset=select[select.metric.eq("gpp")]
    gpp_overlap=int(((subset.lo_2<=0) & (subset.hi_2>=0)).sum())
    evi=select[select.metric.eq("evi")]
    evi_spatial=int(((evi.lo_2>0) & (evi.lo_4>0)).sum())
    scenario=data(TS/"scenario_manifest.csv")
    ncf=int(scenario[scenario.final_reason.eq("accepted_both")].n.sum()) if len(scenario) else 0
    followup=data(TS/"exploratory_followup_order.csv")
    if len(followup):
        follow=md_table(followup,["name","grade","adequate_support_rows","within_contrast_direction_agreement"],
                        ["现象","证据等级","有支持的对比数","可比对比的方向一致度"])
    else:
        follow="待已打开时空检验完成后合并证据排序。"
    p=RES/"review_round2/model_protocol_summary.json"
    cards=[
        q for q in (RES/"sequence").glob("development_*_dt2_s42_w64/receipt.json")
        if q.is_file()
    ]
    fit=[read_json(f) for f in cards]
    gpu=[q for q in fit if q.get("peak_gpu_allocated_bytes") is not None]
    rates=[q["processed_windows"]/q["elapsed_seconds"] for q in fit if q.get("elapsed_seconds")]
    rate_text=f"代表开发训练的吞吐量中位数为 {np.median(rates):,.0f} 个窗口/秒。" if rates else ""
    return f"""### 直接观测、反例和样本选择

下表比较主 32 日窗口中的旱中减旱前配对异常。EVI 的单位为指数，GPP 的单位为 kg C m⁻² day⁻¹。每项均使用同网格天然林与人工林的原生生态支持。

{effect_table}

表中的 {len(evi)} 组 EVI 对比有 {evi_spatial} 组在 2° 与 4° 的空间块区间中同向为正。{len(subset)} 组 GPP 对比有 {gpp_overlap} 组 2° 区间包含零。该差异限于配对观测总体，考虑指标个别测量误差、覆盖差异和事前登记的多重比较。2014 剔除、严格双期和共同 EVI/GPP 条件分别改变可观测总体。恢复区间纳入后续再次干旱和未知截尾，混合网格的 SIF 可帮助核查产品依赖。[逐年、逐区和剔除表](../runs/observation_resume/H03_observed_cluster_leaveout/results.csv) · [恢复观察和上下界](../tables/recovery_followup_and_history.csv)

### 模型与计算

全国任务保存真实训练、逐样本预测和开放目标对应关系。开发时间和空间折用于配置选择，打开过的年份作迁移验证。机器有 144 个 CPU 逻辑核心和四张 48 GB RTX A6000，独立任务按可用显存调度。上述代表配置有 {len(fit)} 个训练回执，其中 {len(gpu)} 个带实际 GPU 显存记录。{rate_text} 共同协议已记录 {read_json(p)['model_arms_verified'] if p.is_file() else 0} 个经核验的任务或比较臂。模型有效性结合简单基线与配对误差差评估，季节分层、FD/SD、速度、剂量、短事件及历史缺测分层保留原生分母。[模型比较](06_model_evaluation.md) · [基线和消融](../tables/model_ablation.csv)

### 条件解释和候选

树与时序模型共有 {ncf:,} 条情景输入通过联合支持，含 CF0 恒等和 CF4 安慰剂，按情景计数。土壤和森林归因仍受共同影响因素、空间分辨率和 MOD17 算法限制。

{follow}

后续排序同时保存当前证据、竞争解释及能够区分解释的独立检验。真实林龄、两林型在同网格内的水分差以及森林转换干预效应缺少识别条件。[情景与负对照](07_explanation_and_controls.md) · [方法文献](literature_to_experiment.md)
"""


def final_check(state):
    import scripts.itemized_resume_audit as acceptance
    verify_frozen()
    registration=read_json(ROOT/"registration.json")
    assert sha(ROOT/"experiment_matrix.yaml")==registration["matrix_sha256"]
    proof=RES/"review_round2/model_protocol_summary.json"
    assert read_json(proof)["status"]=="PASS"
    assert read_json(RES/"P1/provenance_embargo/receipt.json")["clean_confirmation_status"]=="UNVERIFIED_KEEP_SEALED"
    required=[RES/"review_round2/candidate_selection.json",RES/"review_round2/itemized_acceptance.csv",
      TS/"model_metrics.csv",TS/"model_ablation.csv",TS/"scenario_manifest.csv",TS/"robustness_matrix.csv",
      TS/"finding_registry_round2.csv",TS/"exploratory_followup_order.csv",TS/"evidence_grades.csv",
      TS/"model_learning_curves.csv",TS/"model_training_resources.csv",ROOT/"artifact_index.csv",
      REPORTS/"literature_to_experiment.md",REPORTS/"experiment_log.md"]
    required.extend(REPORTS/x for x in HANDOFF)
    for p in required:
        assert p.is_file() and p.stat().st_size>0, p
    log=ROOT/"logs/resume/final_protocol_tests.log"
    with log.open("w",encoding="utf-8") as stream:
        p=subprocess.run([sys.executable,"-m","unittest","discover","-s","tests","-q"],cwd=ROOT,
                         stdout=stream,stderr=subprocess.STDOUT)
    assert p.returncode==0, log
    proofs=[]
    for r in state:
        if r["experiment_id"]=="H05" and r["subtask_id"]=="full_matrix_review":
            continue
        p=RES/r["experiment_id"]/r["subtask_id"]/"receipt.json"
        assert p.exists() and str(read_json(p).get("status","")).startswith("PASS"), p
        q=read_json(p)
        if str(Path(acceptance.__file__).relative_to(ROOT)) in q.get("provenance",{}).get("code",{}):
            assert all(acceptance.evidence_matches(e) for e in q["evidence"]), p
        proofs.append({"key":r["experiment_id"]+"."+r["subtask_id"],"receipt_sha256":sha(p)})
    assert len(proofs)==199
    n_tests=re.search(r"Ran (\d+) tests?",log.read_text(encoding="utf-8"))
    assert n_tests and int(n_tests[1])>=10
    prior_log=RES/"P0/prior_17_tests/tests.log"
    assert re.search(r"Ran 17 tests",prior_log.read_text(encoding="utf-8"))
    save_json(RES/"H05/full_matrix_review/receipt.json",{"status":"PASS","rows":len(proofs),
         "review_utc":now(),"input_proofs":proofs,"independent_software_tests":int(n_tests[1]),
         "prior_protocol_tests":17,"prior_protocol_test_log_sha256":sha(prior_log),"test_log_sha256":sha(log)})
    from scripts.run import publish_state
    publish_state({("H05","full_matrix_review"):{"state":"EXECUTED","finished_utc":now(),
           "result_path":"runs/H05/full_matrix_review/receipt.json","log_path":"logs/resume/final_protocol_tests.log"}})
    acceptance.run()
    return required


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--finalize",action="store_true")
    args=p.parse_args()
    with (ROOT/"experiment_status.csv").open(newline="",encoding="utf-8") as f:
        state=list(csv.DictReader(f))
    assert len(state)==200 and len({(x["experiment_id"],x["subtask_id"]) for x in state})==200
    for r in state: r["section"]=r["experiment_id"][0]
    sections(state)
    remaining=[r for r in state if r["state"] not in ("EXECUTED","EXECUTED_NULL")]
    blockers=[r for r in remaining if r["state"].startswith("BLOCKED") or r["state"]=="NOT_APPLICABLE_SCIENTIFIC"]
    pending_only_review=all((r["experiment_id"],r["subtask_id"])==("H05","full_matrix_review") for r in remaining)
    full=args.finalize and pending_only_review and not blockers
    if full:
        needed=final_check(state)
        remaining=[]
        with (ROOT/"experiment_status.csv").open(newline="",encoding="utf-8") as f:
            state=list(csv.DictReader(f))
        assert all(r["state"] in ("EXECUTED","EXECUTED_NULL") for r in state)
        for r in state:
            r["section"]=r["experiment_id"][0]
        sections(state)
    totals=Counter(r["state"] for r in state)
    status="FULL_MATRIX_EXECUTED" if full else "RUN_IN_PROGRESS"
    overview=f"""
**{status}**。验收登记 48 个主任务，200 个子项。已核验 {200-len(remaining)} 项，待核验 {len(remaining)} 项。有效零结果与数据缺失按各自证据保存。

状态计数为 {dict(totals)}。

{md_table(pd.DataFrame(remaining),["experiment_id","subtask_id","state","reason"],["实验","子项","状态","证据缺口"],200) if remaining else "各子项的实验回执已按注册表交叉核验。"}

冻结数据审计使用版本摘要 {sha(META/"dataset_version.json")}。完整性索引区分模型权重、逐样本结果和科学解释。当前状态只反映最近一次已复核的落盘证据。
"""
    audit=report("completion_audit.md","Round 2 自动验收",overview)
    major=[f"- [{n.removesuffix('.md').replace('_',' ')}]({n})" for n in HANDOFF]
    overview=f"""本轮围绕持续干旱的原生生态观测、历史状态及跨空间迁移开展。当前已核验 {200-len(remaining)}/200 个子项。完成状态为 {status}。

## 可以复核的实证结果

全国配对视图对齐同一网格和合成期。观察到的 SIF 一致性、跨网格匹配、连续水分暴露和重复旱情对照按不同支持群体解释。水文变化、生态恢复与情景模型预测各自保留原始支持和不确定性。绝对效应较小、方向不稳、或观测窗口不足的结果一并保留。

时序模型按事件重建、同期开窗重建、起报前预测和水文风险分开。检索供体、季节参考、外生变量和局地校准按任务保留审计，模型指标和观测效应各自有单位、样本与区间。

2015–2016 年目标仍封存。P1 缺乏证明其为洁净确认数据的审计链，后续独立确认使用已保存的外部年份或独立产品协议。现有来源支持观察关联及迁移诊断。

{main_evidence()}

## 实验分章

{chr(10).join(major)}

[证据登记](../tables/finding_registry_round2.csv) · [后续现象排序](../tables/exploratory_followup_order.csv) · [最终验收](completion_audit.md) · [原始运行日志](experiment_log.md)
"""
    path=report("final_autoresearch_round2.md" if full else "round2_resume_results.md","森林生态 Round 2 实验报告",overview)
    if full:
        from scripts.progress_audit import audit as inventory_audit
        snapshot=inventory_audit()
        assert not snapshot["unresolved"] and len(snapshot["task_specific_pass_receipts"])==200
        final={str(f.relative_to(ROOT)):sha(f) for f in [*needed,audit,path]}
        save_json(ROOT/"final_receipt.json",{"status":status,"registered_major_tasks":48,"registered_subtasks":200,
          "completed_subtasks":200,"unresolved_subtasks":0,"version_sha256":sha(META/"dataset_version.json"),
          "matrix_sha256":sha(ROOT/"experiment_matrix.yaml"),"artifacts":final,"utc":now()})
        snapshot["status"]=status
        snapshot["final_receipt_sha256"]=sha(ROOT/"final_receipt.json")
        save_json(RES/"progress_snapshot.json",snapshot)
    print("ROUND2_REPORT",status,200-len(remaining),len(remaining),path,flush=True)
    if args.finalize and not full:
        raise SystemExit(2)


if __name__=="__main__":
    main()
