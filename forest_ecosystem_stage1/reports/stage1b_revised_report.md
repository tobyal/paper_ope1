# Stage 1B Revised 执行报告

更新：2026-12-05T15:51:14.972983+00:00

当前验收状态：**STAGE_1B_REVISED_PASS**。这是基于实际文件和逐网格日历的状态，不能把少量日期或下载器成功视为长期数据完成。

## 已执行成果

D1 已完成正式迁移：CVP 七期（1990–2020，每五年一期），Natural=2，Planted=33，NoData=-128；本地说明、ZIP CRC 和 SHA 已核验。旧 31 期 D1 完整保留并设为 DEPRECATED，类别未猜测，不进入科学处理。

D5 V4 的 2019 ZIP 已通过发布方 MD5、压缩包和原生栅格检查；2003–2020 共 18 个公开年度文件实际 Range 探测通过。V2/V4 原点/范围不同，已进行 220 个地理位置样本对照。许可证未明确，历史产品可能使用未来输入，V4 仍为候选，V2 未被替换或混合。

D3/D4 已实现真实签名 COG 原生窗口流式读取、严格 QA、森林面积交叠聚合、共同支持检查和结构化保存。四个年份共 8 组真实 A/B 对照，以及 4 个跨年/源日期异常案例通过。MOD09A1 实际八日窗口可跨年，GPP 年末累计周期为 5/6 天；配对排除超出 GPP 周期的 EVI 观测。D2 改为每块最多 128 天、896 波段，绕过实测 GEE 下载 1024 波段上限；28 个新网格/日期/变量值与在线源精确核对。GEE 未提交全国批任务、未取消其他项目任务，实际 EECU 未由同步接口提供，不虚构消耗。

## 连续覆盖

| dataset | region | groups | expected_steps_per_group | minimum_processed_steps | maximum_processed_steps | all_groups_complete |
|---|---|---|---|---|---|---|
| D2 | northeast | 25 | 14610 | 14610 | 14610 | True |
| D2 | southeast | 25 | 14610 | 14610 | 14610 | True |
| D3 | northeast | 50 | 828 | 828 | 828 | True |
| D3 | southeast | 50 | 828 | 828 | 828 | True |
| D4 | northeast | 50 | 828 | 828 | 828 | True |
| D4 | southeast | 50 | 828 | 828 | 828 | True |


完整明细 continuous_research_data_coverage.csv 区分预期、已发现、已读取、已聚合、有有效观测和面积充分的时间步；缺失项在 continuous_pilot_missing_items.csv。D2 必须 14610 天，D3/D4 必须各 828 期，空间为全部 50 个研究网格。自然云雪缺测不人为补全。

## 辅助数据与完整性

辅助数据完整验收：True。D6/D8 逐网格逐森林类型的年度/月度日历在 auxiliary_continuous_coverage.csv；D6 类别面积总和、D8 有效面积与燃烧面积边界已验证。D6 包含源产品的类别回填/重标记，QC 直方图保留，不称为直接年度测量。必要静态文件共 10 个，D10 本地提取 6 个分区；2018 年 1–4 月真实缺测保留，2019/2020 年缺少标准差变量按源实际结构记录。原始文件完整性：PASS。

## 存储与质量

当前原始数据 31.2401 GiB，结构化及检查点 0.7186 GiB，新缓存 0.0000 GiB，预算仍为 80 GiB。已有原始数据没有删除。代表性 raw/stream 编码成本对照、当前有效观测比例、网络响应体计量、抽样内存/临时峰值分别见 streaming_pipeline_validation.md、aggregation_quality_report.md、data_processing_provenance.md 与 stage1b_resource_monitor.json。不能把抽样峰值说成精确系统峰值。

全国核心结构化数据情景见 revised_national_storage_estimate.md；全国有效格网与每期森林组尚需逐地理交叠确认，网络与临时空间不能直接按 1.8 TiB 或存储节省率推断。当前未自动启动全国全量获取。

## 验收问题逐项回答

1. D1 正式替换：是，旧数据保留且隔离。
2. D5 可行替代：V4 公开年度访问及代表文件可行，许可/版本决策仍待处理，未正式替代。
3. D3/D4 流式读取：已真实运行。
4. 新旧数值一致：四年八组通过。
5. QA：对应产品官方规则、严格筛选、实际样本及自动化测试通过；全国长期质量不预先保证。
6. 原始数据保护：全部保留，清理器只允许新建、明确标记且验证完成的临时文件。
7. 当前研究网格：50，两个连续区域。
8. 核心时间跨度完整：True，以日历表为准。
9. 有效观测比例：aggregation_quality_statistics.csv 的分地区、分组、分产品实测值。
10. 永久空间节省：真实对照的编码成本见对照表，已有数据未删除，未声称释放磁盘。
11. 网络量：成功处理记录中的响应体 8,022,029,287 字节，范围与未计量项明确列出。
12. 临时峰值：监测 JSON 的实测抽样值；原始 COG 在内存处理。
13. 全国空间：仅基于实测单行压缩成本的情景估算，当前不是已验证全国规模。
14. 全国扩展条件：继续以完整试验时序、来源与资源验收为前提；本轮不启动全国。

## 源批次与失败恢复

2014 GPP 的同一 Collection 061 存在重复生产批次，程序拒绝重复聚合；原始完整目录和四个真实窗口对照已保留，只按生产 UTC 选择最新批次，不依据数值选择，不跨 Collection。应用与补算状态见 gpp_production_version_review.json 和 processing_failure_resolution.csv。已验证 EVI 均值不能恢复像元交集，必要的配对原生重读流量单独记录。旧失败记录不删除，是否恢复由真实完整输出证明。

## 未完成/限制

- D5 V4 license not specified; formal active version remains V2.0
- National compressed-block transfer and full-scale resource costs not yet validated

未开展干旱识别、异常值/恢复分析、科学假设检验或机器学习训练，没有生成生态科学结论。现有测试 38 项通过。所有数字来自本次真实状态；执行仍可从检查点继续。

## 跨年共同支持实证与最终门槛

| region | date | EVI_period_end | GPP_period_end | spatial_only_joint_native_pixels | temporally_valid_joint_native_pixels | next_year_joint_pixels_excluded | paired_valid_forest_area_m2 | saved_results_equal | absolute_tolerance |
|---|---|---|---|---|---|---|---|---|---|
| southeast | 2003-12-27 | 2004-01-03 | 2003-12-31 | 21685 | 17674 | 4011 | 1818769962.2796862 | True | 1e-10 |
| northeast | 2003-12-27 | 2004-01-03 | 2003-12-31 | 342 | 334 | 8 | 22465622.35858302 | True | 1e-10 |

上述结果由保留的原生 EVI 及同周期 GPP 窗口重新计算；比较容差为绝对 1e-10。完整来源见 year_end_common_support_validation.json。

最终真实数据验收测试：7 项已执行，全部通过且未跳过：True。只有核心与辅助日历、原始文件完整性、现行 QA 实数据对照及这七项验收同时满足，才输出 PASS。

全国扩展尚不直接放行：当前两试验区各实际相交一个 MODIS 瓦片；跨瓦片共同支持配对和 D8 分区归并还需专门边界案例验证。全国资源估算是规划情景，不能代替跨区质量、调度和预算验收。

恢复身份加固保留了 1564 个已有配对 payload 的原始数值，以及 518 个辅助任务的全部科学列。对应审计见 paired_checkpoint_identity_upgrade.json 与 auxiliary_resume_identity_migration.json。配对恢复会检查两项实际输入的源批次、窗口、地理变换和 payload SHA；仅有结果文件存在不足以跳过。短暂发布失败的已验证 payload 得到保留，原失败尝试通过数据库、failed_attempt_history 和运行日志继续追溯。

## 需要保留的源质量缺口

2014 年 GPP 四个保留代表窗口（两区的 1 月 1 日、7 月 12 日）实测 QA 全为原生填充值 255，未作为有效观测。逐期原生质量计数及整数/QA 直方图见 gpp_2014_source_quality_note.md 和 gpp_2014_fill_window_evidence.json。缺口原因未确定，不归因为云或生态变化。完整处理日历不表示每期均有可用观测。

## 实测质量与资源摘要

| region | forest_type | EVI_valid_forest_area_percent | GPP_valid_forest_area_percent |
|---|---|---|---|
| northeast | natural | 39.23 | 54.41 |
| northeast | planted | 30.99 | 45.09 |
| southeast | natural | 45.22 | 54.19 |
| southeast | planted | 48.21 | 58.97 |

比例的分母为各期实际参考森林地图对应的目标面积总和；东北人工林的正目标面积 grid-date 只有 1,058/20,700，不能把零目标面积当成云造成的缺测或可用人工林样本。

代表样本仅保留结构化结果相较“原始窗口与结果同时保存”的编码成本减少 75.22%，未释放任何已有文件空间。含元数据、研究数据和历史检查点的当前审计占用约 32.256 GiB，低于 80 GiB 预算。已计量响应体下界 7.895 GiB；抽样 Python RSS 峰值 2.568 GiB，监测期间临时输出/事务峰值 44.39 MiB。各指标范围和监测前未覆盖阶段另见资源报告。

全国核心 D2/D3/D4 Parquet 规划情景为 30.31–43.18 GiB；检查点副本、空间索引、辅助数据、旧原始文件及其他开销须另计。这是代表区压缩成本外推，不能据此直接启动全国任务。

失败恢复：99/99 条检查点失败记录，以及 95/95 条原生读取失败日志已有完整输出证据；两类事件有重叠，不能相加。最后一个缺失配对曾由验收入口拒绝，修复后才运行并通过全部 38 项测试。证据见 logged_native_read_failure_resolution.csv、processing_failure_resolution.csv 与运行日志。
