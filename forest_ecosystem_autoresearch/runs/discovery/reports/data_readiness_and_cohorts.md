# 数据核查和实验队列

Stage 1C 权威状态为 `FINAL_DATASET_READY`，冻结时间 2026-12-07T06:56:02.295578+00:00。验收记录、最终校验清单、空间及林型注册表、原始分区清单、变量字典和区域映射均通过冻结哈希检查。数据路径由 `common.py` 默认指向服务器冻结目录，可用 `FOREST_STAGE1C_ROOT` 指定同版本副本。

正式范围 31,837 个历史获取网格、47,539 个历史林型组合。本运行覆盖 26,112 个网格、164 个 2° 空间块、7 个固定地理报告区。ERA5 五日时段完整性按每年 73 槽核查，测量变量需满足实际窗口天数。生态输入核对每期分组键、严格较早的 CVP 及原始时间支持。只读取 1981–2014 水文和 2003–2014 生态数值作为本实验输入。Parquet 物理文件跨多个空间块，解码时也经过保留区行，按块筛除后，保留区行不用于参考期估计、事件识别、效应统计或调参。

唯一水文事件候选计数 `{'accepted': 1100017, 'no_observed_above40_anchor': 594076, 'shorter_than_four_pentads': 424673, 'right_edge': 4738}`。生态窗口筛选 `{'dry_crossing_outside_may_sep': 286385, 'enrolled': 286079, 'window_crosses_year_or_followup_boundary': 38301}`。各指标在窗口、原生 QA、森林资格及季节参考上的流失如下。

```
metric  dry_support_status                    
evi     analyzable                                  7408
        either_map_ineligible                     188372
        insufficient_composite_calendar            56738
        insufficient_native_qa_or_time_support     28556
        insufficient_seasonal_baseline              5005
gpp     analyzable                                 16303
        either_map_ineligible                     188372
        insufficient_composite_calendar            56738
        insufficient_native_qa_or_time_support     18848
        insufficient_seasonal_baseline              5818
```

主分析要求两林型均达到冻结的 50% 有效森林面积门槛，在同一合成期内比较。EVI 另用实际像元观测日期上下界，GPP 用原始合成期起止和平均率。旱中 GPP 累计只覆盖观测到的合成期天数。样本以 `hydro_event_id × forest_type` 标识，指标与参考口径另列；没有观测的阶段保留缺测。D5 未采用，SIF 未分林型分析，历史损失 2021–2025 未进入特征或筛选。

图表、样本流和阶段原因均可从 `../tables/` 复核。已知气象缺口、原生产品 QA、源时间语义和地理报告区限制沿用 Stage 1C 的数据质量与限制报告。
