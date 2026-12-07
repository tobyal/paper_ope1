# Stage 1C 最终验收

FINAL_DATASET_READY

验收完成 UTC：2026-12-07T06:56:02.295578+00:00。全部全国处理日历已完成；逐网格、逐森林类型和逐年份质量审计、主键及历史身份检查通过。生态 828 期、火灾 242 月、土地覆盖 18 年；完整气象 1981–2020 与 SIF 既定 123 期均纳入验收。

D5 明确不采用。自然源缺测、QA 拒绝及有效森林面积不足均保留。区域覆盖预警 54 项，详见 regional_ecological_availability.csv；100 个网格是覆盖预警参考，不是统计显著性保证。未开展科学实验。

正式数据：`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1/data/processed/final_research_dataset_v1`。冻结元数据：`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1/data/metadata/final_dataset_v1`。代码、来源、处理证据及 SHA-256 清单已冻结。

                   table  verified_partitions  published_physical_rows  selected_domain_logical_rows  duplicate_keys_within_partitions                                 status
  forest_grid_attributes                  247                   441917                        222859                                 0 PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT
           climate_daily                 4080                465138570                     465138570                                 0 PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT
        hydrology_pentad                 1360                 92964040                      92964040                                 0 PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT
   ecological_timeseries                  828                 39362292                      39362292                                 0 PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT
forest_annual_attributes                   25                  1188475                       1188475                                 0 PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT
     disturbance_history                  262                 12455218                      12455218                                 0 PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT
          sif_validation                  123                  3915951                       3915951                                 0 PASS_COMPLETE_PROCESSING_AND_KEY_AUDIT

缺测分布见 missing_observations.csv 和 ecological_missing_run_distribution.csv；辅助变量覆盖见 auxiliary_coverage.csv。完整气象源字段、系统性缺失和保留异常的计数见 stage1c_climate_source_quality.md 及同名 JSON 证据。
