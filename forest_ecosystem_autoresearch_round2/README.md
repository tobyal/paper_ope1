# 森林生态 Round 2

最终验收覆盖 48 个主任务和 200 个子项。冻结输入来自 Stage 1C，2015–2016 年生态目标保持封存。

- [中文总报告](reports/final_autoresearch_round2.md)及 A–H 分章
- [逐项验收表](runs/review_round2/itemized_acceptance.csv)和[最终验收](reports/completion_audit.md)
- [核心实验汇总表](tables/)和[图件](figures/)
- [模型指标](tables/model_metrics.csv)、[模型消融](tables/model_ablation.csv)、[稳健性](tables/robustness_matrix.csv)和[情景覆盖统计](tables/scenario_manifest.csv)
- [最终回执](final_receipt.json)和[服务器产物哈希索引](artifact_index.csv)

本目录发布原样报告、核心统计、联合迁移分层表及审计回执。索引同时记录服务器上的逐样本预测、完整情景台账和其他运行产物。章节中对应的逐样本链接可在服务器运行目录解析，公开的情景覆盖与判定原因见上方汇总表。

复现使用 `configs/` 中的实际 Python 版本清单和 [运行入口说明](reports/experiment_log.md)。可用环境变量 `FOREST_STAGE1C_ROOT`、`FOREST_ROUND1_ROOT` 指定本地已有的冻结输入。逐项回执与最终报告使用原始产物的 SHA-256。
