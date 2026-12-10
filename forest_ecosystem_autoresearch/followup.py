"""Exploratory response to the pilot's EVI post-drought clue."""
import argparse
import datetime as dt

import numpy as np
import pandas as pd

from common import ROOT, json_atomic, sha
from summarize import comparisons, clusters


def main(stage):
    folder=ROOT/"runs"/stage/"tables"
    if not (folder/"report_complete.json").exists():
        raise RuntimeError("Complete the main report first")
    result=[]
    for variant in ("median","mean","no2014","joint"):
        for metric in ("evi","gpp"):
            pair,_=comparisons(folder,variant,metric)
            both=pair.dropna(subset=["dry","post"]).copy()
            both["post_minus_dry"]=both.post-both.dry
            triple=both.dropna(subset=["pre"]).copy()
            triple["post_minus_pre"]=triple.post-triple.pre
            strata=[
                ("all_with_dry_and_post",both,"post_minus_dry"),
                ("exclude_overlap_with_preceding_drought",
                 both[~both.preceding_dry_overlaps_pre_window],"post_minus_dry"),
                ("all_three_phases",triple,"post_minus_pre"),
                ("all_three_phases",triple,"post_minus_dry"),
            ]
            if variant=="median":
                for kind,sub in both.groupby("drought_type"):
                    strata.append((kind,sub,"post_minus_dry"))
                for name in sorted(pair.region.unique()):
                    strata.append(("exclude_region:"+name,both[~both.region.eq(name)],"post_minus_dry"))
            for stratum,sample,field in strata:
                for block in ("block_2","block_4"):
                    result.append((variant,metric,stratum,field,block,*clusters(sample,field,block)))
    f=pd.DataFrame(result,columns=["variant","metric","stratum","endpoint","block","events","grids",
        "blocks","estimate","lo95","hi95","lo97_5","hi97_5"])
    f["status"]="post_pilot_exploratory"
    f["unit"]=np.where(f.metric.eq("evi"),"EVI units","g C m-2 day-1")
    f.to_csv(folder/"post_drought_followup.csv",index=False)
    focus=f[(f.variant=="median")&(f.block=="block_2")&
            f.stratum.isin(["all_with_dry_and_post","all_three_phases"])]
    lines=["# 旱后异常线索的同事件检验", "",
       "先导发现 EVI 在水分恢复后出现负的林型异常差。此项为先导后登记的探索检验，"
       "计算同一事件的人工林−天然林差值在两个阶段之间变化。全国发现区扩展包含先导网格，"
       "结果仍属探索。时间和空间确认集保留。", "",
       "| 指标 | 对比 | 队列 | 事件 / 网格 / 2°块 | 效应 | 95% 区间 |",
       "|---|---|---|---:|---:|---:|"]
    labels={"post_minus_dry":"旱后差减旱中差","post_minus_pre":"旱后差减旱前差",
            "all_with_dry_and_post":"旱中及旱后均有支持",
            "all_three_phases":"旱前、旱中及旱后均有支持"}
    for row in focus.itertuples():
        interval=f"[{row.lo95:+.5f}, {row.hi95:+.5f}]" if np.isfinite(row.lo95) else "少于 10 块"
        lines.append(f"| {row.metric.upper()} | {labels[row.endpoint]} | {labels[row.stratum]} | "
                     f"{row.events:,} / {row.grids:,} / {row.blocks:,} | {row.estimate:+.5f} | {interval} |")
    lines += ["","每网格等权，报告 EVI 原单位与 GPP 的 g C m⁻² day⁻¹。"
       "替代基线、2014 剔除、共同面积、重复事件、逐区剔除和 4° 块结果见 ../tables/post_drought_followup.csv。",
       "阶段差能排除这两个阶段使用了不同事件样本这一解释。分析仍以都有足够观测的事件为条件，"
       "不能排除随季节变化的采样、亚网格组成和产品依赖。估计的是异常轨迹变化，"
       "无法从短随访中的有观测样本推出两类森林总体恢复时间。"]
    report=folder.parent/"reports"/"post_drought_followup.md"
    report.write_text("\n".join(lines)+"\n",encoding="utf-8")
    json_atomic(folder/"post_drought_followup_receipt.json",{"stage":stage,
       "registered_after_pilot":True,"utc":dt.datetime.now(dt.timezone.utc).isoformat(),
       "command":f"python followup.py {stage}","code_sha256":sha(ROOT/"followup.py"),
       "main_report_sha256":sha(folder/"report_complete.json"),"n_contrasts":len(f),
       "report_sha256":sha(report),"confirmation_outcomes_used":False})
    print("POST_DROUGHT_FOLLOWUP",stage,len(f),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["pilot","discovery"])
    main(parser.parse_args().stage)
