"""Document R04's literature decisions and completed scientific comparisons."""
import datetime as dt
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import ROOT,json_atomic,sha
from confirmation_report import evaluate
from extension_context import RUN,DISC,ARMS,registration

TABLE=RUN/"tables"
REPORT=RUN/"reports"
LABELS={"discovery":"发现区","temporal":"时间留出","space_calibrated":"空间留出",
        "joint_calibrated":"时空联合留出","common_evi_gpp_discovery":"共同观测发现区"}


def display(x,precision=4):
    return f"{x:+.{precision}f}" if np.isfinite(x) else "不可估"


def interval(row):
    return f"［{display(row.lo95)}，{display(row.hi95)}］" if np.isfinite(row.lo95) else "支持不足"


def wetness():
    f=pd.read_parquet(TABLE/"recovery_bound_events.parquet")
    hydro=pd.read_parquet(DISC/"hydro_events.parquet",columns=["hydro_event_id","post_20ish_day_precip_mm"])
    f=f.merge(hydro,on="hydro_event_id",validate="many_to_one")
    # Use only windows where the next event did not truncate recorded follow-up.
    f=f[~f.followup_truncated_by_repeat].copy()
    f["precip_band"]=pd.cut(f.post_20ish_day_precip_mm,[-np.inf,25,75,np.inf],
         labels=["<25","25–75","≥75"],right=False).astype(object).fillna("missing")
    results=[]
    for (metric,band),g in f.groupby(["metric","precip_band"]):
        for endpoint in ("difference_lower","difference_upper"):
            results.append((metric,band,endpoint,*evaluate(g,endpoint,"block_2")))
    result=pd.DataFrame(results,columns=["metric","post_four_pentads_precip_mm","endpoint","events",
                                        "grids","blocks","estimate","lo95","hi95"])
    result.to_csv(TABLE/"recovery_wetness_bounds.csv",index=False)
    return result


def main():
    registration()
    names=("features","model","recovery","definition","trajectories","proxy")
    for name in names:
        assert json.loads((RUN/(name+"_complete.json")).read_text())["status"]=="PASS"
    REPORT.mkdir(exist_ok=True)
    (RUN/"figures").mkdir(exist_ok=True)
    m=pd.read_csv(TABLE/"model_transfer.csv")
    primary=m[m.trial.isin(ARMS)]
    assert len(primary)==18 and np.isfinite(primary.gain_lo95).all()
    rows=[]
    for arm in ARMS:
        f=primary[primary.trial.eq(arm)]
        a=f[f.model.eq("mean")].iloc[0]
        b=f[~f.model.eq("mean")].sort_values("mae").iloc[0]
        rows.append(f"| {LABELS[arm]} | {a.test_events:,} | {a.mae:.5f} | {b.model} / {b.mae:.5f} | "
                    f"{display(b.mae_gain_vs_mean)} ［{display(b.gain_lo95)}，{display(b.gain_hi95)}］ |")
    fig,ax=plt.subplots(figsize=(9,3.3),layout="constrained")
    for i,arm in enumerate(ARMS):
        f=primary[primary.trial.eq(arm)&~primary.model.eq("mean")]
        pos=np.arange(len(f))+(i-1)*.22
        text={"temporal":"Temporal","space_calibrated":"Spatial","joint_calibrated":"Joint"}[arm]
        ax.errorbar(pos,f.mae_gain_vs_mean,
             yerr=np.maximum(0,np.vstack([f.mae_gain_vs_mean-f.gain_lo95,f.gain_hi95-f.mae_gain_vs_mean])),
             fmt="o",capsize=3,label=text)
    ax.axhline(0,color="0.5",ls="--")
    ax.set_xticks(np.arange(len(f)),["Season &\nbackground","Hydrology","Weather","Terrain","Quadratic"])
    ax.set_ylabel("MAE reduction vs mean baseline")
    ax.legend(frameon=False,loc="upper right")
    fig.savefig(RUN/"figures/model_transfer.png",dpi=180)
    plt.close(fig)
    models="\n".join(rows)
    p=pd.read_csv(TABLE/"proxy_weather_associations.csv")
    p=p[p.feature.eq("dry_temperature_c")&p.block.eq("block_2")]
    lines=[]
    for r in p.itertuples():
        unit="异常变化标准差/温度标准差" if r.sample=="common_evi_gpp_discovery" else "GPP 速率/温度标准差"
        lines.append(f"| {LABELS[r.sample]} | {r.target.upper()} | {r.events:,} / {r.grids:,} / {r.blocks} | "
                    f"{display(r.estimate)} {interval(r)} | {unit} |")
    bounds=pd.read_csv(TABLE/"recovery_bounds.csv")
    bounds=bounds[bounds.stratum.eq("all")].set_index(["metric","endpoint"])
    recover=[]
    for kind in ("evi","gpp"):
        left=bounds.loc[(kind,"difference_lower")]
        right=bounds.loc[(kind,"difference_upper")]
        recover.append(f"| {kind.upper()} | {int(left.events):,} | {100*left.estimate:+.1f} 至 "
                       f"{100*right.estimate:+.1f} pp |")
    rule=json.loads((RUN/"definition_complete.json").read_text())
    s=pd.read_csv(TABLE/"strict_definition_gpp.csv")
    strict=[]
    for arm,g in s.groupby("arm",sort=False):
        broad=g[g.definition.eq("original_fd")].iloc[0]
        narrow=g[g.definition.eq("strict_subset")].iloc[0]
        strict.append(f"| {LABELS[arm]} | {int(broad.events):,} → {int(narrow.events):,} | "
                      f"{display(broad.estimate)} {interval(broad)} | {display(narrow.estimate)} {interval(narrow)} |")
    d=pd.read_csv(TABLE/"prior_disturbance_sensitivity.csv")
    d=d[d.arm.eq("temporal")&d.prior_disturbance_status.ne("all")]
    distress=[]
    descriptions={"unknown_prior":"至少一项先期记录支持不足",
          "both_sources_covered_without_detected_disturbance":"两类均有支持，未检出",
          "both_sources_covered_with_detected_disturbance":"两类均有支持，检出至少一项"}
    for r in d.itertuples():
        distress.append(f"| {descriptions[r.prior_disturbance_status]} | {r.events:,} | {display(r.estimate)} {interval(r)} |")
    wetness()
    (REPORT/"literature_to_experiment.md").write_text("""
# 从论文问题到可执行对照

- **Yang 等，母论文 §§2.2–2.4、3.1–3.3。** 历史曝险的对象是土壤水分，MPDD 可在当前 ERA5-Land 共同边界可比重做。其 Bi-GRU 允许相应时段的前后气象，属于回顾性重建。空间匹配及树冠、林龄、土壤等属性替换问题不能直接移植到缺少这些属性且共用网格水分的数据。本研究把水文曝险与生态反应分离，把已有气候条件下的 GPP 条件估计作为可选基准。 [期刊原文](https://www.sciopen.com/article/10.1016/j.fecs.2026.100462?issn=2095-6355)
- **O & Park，Methods 与背景气候、响应轨迹部分。** 该研究使用约 30 cm 土层、Gringorten 排位、持续强化和连续复水。在本轮保留 0–1 m 原冻结口径，只对 R01 的骤旱作更严格条件的交集敏感性，以区分事件规则与深度或参考期的影响。背景使用历史土壤体积含水量，未将其当成干燥度/PET。采用同一三阶段队列的轨迹，避免旱前、旱中与旱后样本构成不同。 [期刊原文](https://www.nature.com/articles/s43247-024-01247-4)
- **Jiao 等，摘要与研究范围；复水术语综述。** 前者把复水后的降水条件、重复干旱和持续时间纳入解释。在这里通过真实复水后降水、重复干旱截断及未知结局界限判断观测支持。48 天随访及八日合成无法直接继承其长期恢复时间。 [Jiao 等](https://onlinelibrary.wiley.com/doi/abs/10.1111/gcb.15788) · [复水术语综述](https://nph.onlinelibrary.wiley.com/doi/10.1111/nph.18137)
- **NASA MOD17 C6.1 用户指南，§1 和图 1.1。** 产品的光能利用率使用最低温度和日间 VPD 的缩放，并与吸收辐射及植被输入共同决定 GPP。这里的 ERA5 日均温和近似 VPD 与产品输入不等同，但测量与气象相关性的竞争解释明确存在，因此增加共同面积和同一合成期的 EVI/GPP 温度对照。 [产品指南](https://lpdaac.usgs.gov/documents/972/MOD17_User_Guide_V61.pdf)
- **Pang 等、Ma 等。** 既有研究启发把耐受、恢复、森林组成与气候暴露分别检验。经营林与人工林分类并不等价，冠层高度、林龄和管理记录也不存在可直接采用的字段。当前只做已测地形、面积、先期扰动和严格配对。 [Pang 等](https://www.nature.com/articles/s41467-025-66021-2) · [Ma 等](https://onlinelibrary.wiley.com/doi/10.1111/gcb.70055)
- **Roberts 等，空间分块验证章节。** 在固定的空间块与独立时期分别报告，整网格重复观测成组计权。异地校准用该地早期观测，空间预测结果应按局地校准解读。R04 评估的是已打开的外推基准，不将多次查看当作新的独立验证。 [期刊原文](https://nsojournals.onlinelibrary.wiley.com/doi/10.1111/ecog.02881)
""".strip()+"\n",encoding="utf-8")
    report=f"""
# 自主探索扩展：环境、模型和恢复

R04 观察的是具有严格双林型支持的配对 GPP 旱前至旱中变化。令气候与水文特征来自已发生的事件，模型任务是条件重建。首次独立确认的判定保留，以下分析用来区分竞争解释和评估后续投入。

## 条件模型和可迁移性

事件目标、预测器、训练均值和地理块全部可追溯。六种固定模型使用同一批 {int(primary.train_events.iloc[0]):,} 个发现区事件训练。季节、长期土壤水分和位置作为背景，依次加入事件剂量、先期水分事件、天气、地形与森林面积，比较固定岭回归及有限二次项。没有使用目标生态值或生态 QA 值作为输入。MAE 和 RMSE 按网格等权。2013–2014 接口检查共享历史季节参照，只作为发现范围内的工程检查，不能视作独立时间检验。

| 迁移检验 | 事件 | 均值 MAE | 最低非均值 MAE | 相对均值 MAE 改善与区间 |
|---|---:|---:|---|---:|
{models}

已打开的三种迁移基准中，各模型的误差改善区间均包含零或更差。这个证据支持保留均值基线，现阶段没有依据升级到深度网络或报告模型反事实。表同时保留排除 2014 年训练目标的敏感性，范围列用训练边际 1–99% 给出粗略共同支持提示，不能替代联合重叠。逐事件误差和模型预测保存在服务器。

## 温度、产品与先期扰动

发现同网格较热事件的 GPP 差异更负后，在各已打开队列重复估计，并在发现区要求两指标使用完全相同的旱前和旱中合成槽及联合原生面积。估计在网格内中心化，通过同网格重复事件识别条件关系，其余水文和天气输入同时进入。

| 队列 | 指标 | 事件 / 网格 / 2°块 | 温度系数及区间 | 单位 |
|---|---|---:|---:|---|
{chr(10).join(lines)}

时间留出与发现区的 GPP 温度点估计同向，空间及联合留出的点估计换向。共同观测中 EVI 和 GPP 的温度区间均含零。结果给出了可追查的异质性，尚无法把温度相关性解释为跨地区稳定机制。MOD17 的最低温度与 VPD 缩放使这种比较尤其需要独立生理观测。

先期扰动敏感性仅用前一历年的 Hansen 年损失和 6–9 月火灾。要求两类森林具备覆盖；火灾四个月的覆盖分别核查。缺测保留，未用未来损失字段或同事件之后的扰动。

| 时间留出子组 | 事件 | 旱中减旱前及区间 |
|---|---:|---:|
{chr(10).join(distress)}

## 干旱定义、三阶段轨迹与恢复

在 {rule['accepted_fd']:,} 个原定义骤旱事件中，{rule['strict_fd']:,} 个通过更严格的持续强化、6–18 候总时长和连续复水条件（{100*rule['strict_fd']/rule['accepted_fd']:.1f}%）。该对照改变的是事件条件，保留了原冻结土层、百分位估计与原事件分割。

| 队列 | 原定义 FD → 严格子集事件数 | 原定义 GPP 变化 | 严格子集 GPP 变化 |
|---|---:|---:|---:|
{chr(10).join(strict)}

用同一事件的旱前、旱中与旱后观测制作了[三阶段轨迹](../figures/event_phase_trajectories.png)。这是按阶段对齐的合成结果。连续两期返回基线的生态恢复代理保留原时间区间。仅在两类均出现负旱中异常的事件中估计 32 日内恢复比例的最坏情形界限。

| 指标 | 两类旱中均为负的事件 | 人工林减天然林的恢复概率差识别界限 |
|---|---:|---:|
{chr(10).join(recover)}

界限宽说明缺测下恢复概率差未识别。按复水后四候降水分层的结果也保留；降水分组是旱后环境描述，且仅对未被后续干旱截断的样本，不能倒作处理前协变量。

[论文与方法取舍](literature_to_experiment.md) · [模型迁移图](../figures/model_transfer.png) · [全部条件模型](../tables/model_transfer.csv) · [恢复界限](../tables/recovery_bounds.csv)
"""
    (REPORT/"extension_report.md").write_text(report.strip()+"\n",encoding="utf-8")
    files={str(path.relative_to(RUN)):sha(path) for folder in ("tables","reports","figures")
           for path in sorted((RUN/folder).rglob("*")) if path.is_file()}
    json_atomic(RUN/"complete.json",{"status":"PASS","utc":dt.datetime.now(dt.timezone.utc).isoformat(),
          "code_sha256":sha(ROOT/"extension_report.py"),"evidence":files})
    print("R04_REPORT_COMPLETE",len(files),flush=True)


if __name__=="__main__":
    main()
