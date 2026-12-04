# EcoFM Round 2A 实际执行报告

更新：2026-12-05T03:52:42.532343+08:00。结论：**真实数据通路与Batch 0已通过；完整Micro-pilot和生态科学验收尚未完成**。阻塞是实际EECU用量未知及尚未取得历史数据，认证已解决。没有将合成数据、代码通过或单年下载当作科学结论。

## 环境与代码边界

源码 `E:\codex_projects\paper_ope1\EcoFM-RAG-CF`，原始CVP `E:/codex_projects/paper_ope1/dataset`；已有服务器仓库基线 `0bd21295490fa7197c0731672edd184fc2954592`（`main`）。本地交付目录无.git；已有代码增量修复，无重建、无自动push。环境/版本/源码哈希见 [execution_environment.md](execution_environment.md)、[data_manifest.json](data_manifest.json)。Round 1的63项测试及全部合成结果保留，未解释成真实森林性能。

## Phase A–D：真实文件、认证、提取与质量

本地两个原始zip保持不变；实际核实7幅1990–2020年CVP，免费分发版本为1km。说明DOCX核实 **NF=2、PF=33**，NoData=-128，Krasovsky_1940_Albers等面积坐标；逐图SHA/transform/范围/面积见 [cvp_year_manifest.csv](cvp_year_manifest.csv) 和 [cvp_classification_audit.md](cvp_classification_audit.md)。2015/2020与早期网格不一致，候选筛选用明确分类对齐，最终稳定面积取原始五期多边形交集。未上传私有CVP。

GEE Python实际读取项目 `myproject-516718`，2005 ERA5=365幅、MODIS=23幅、参考期目录=7305幅。**目录可访问不等于参考数据已下载**。认证、产品波段及原生投影见 [gee_preflight.json](gee_preflight.json)。ERA5像元中心+0.5约定经过云端对照。MODIS GeoTIFF本地椭球误读问题经原始WKT和云端坐标修正，3点返回精度下误差0；见 [modis_projection_validation.json](modis_projection_validation.json)。

真实CVP候选有界筛选池2400格网，PF/NF各占10%/20%/30%的合格数分别1115/345/67；它不是全国穷尽清单。按地理分散规则冻结30格网，地理层不是官方气候分类。Batch0固定前3，坐标(118.8,28.6)、(123.9,53.0)、(98.1,24.9)，未依据EVI损失筛选。

5个受限直接请求（1气象表、1DEM表、3原生MODIS窗口）已实际回收，总2,060,662字节。交互API没有batch task ID，因此task_id=null，独立逻辑ID及提交/完成/下载/验证状态保留。实际EECU=**UNKNOWN**，不能由墙钟时间换算。缓存回放5项均复用哈希相同文件。详见 [gee_task_manifest.jsonl](gee_task_manifest.jsonl)、[gee_usage_report.csv](gee_usage_report.csv)、[batch0_validation.md](batch0_validation.md)。

真实产物位于 `data/processed/round2a/batch0_v1/`：samples=6、hydro_daily=1095、hydro_pentad=219、eco_series=138。主QA有效EVI/NDVI各55槽；PF/NF共同有效26/69个grid-slot。面积闭合<1e-4；主方法为原生分数面积，相邻中心分类为对照。地形为整ERA5格网均值，不冒称林型地形。

|   qa_threshold | variable   |   expected_slots |   valid_slots |   valid_fraction |
|---------------:|:-----------|-----------------:|--------------:|-----------------:|
|            0.4 | evi        |              138 |            61 |         0.442029 |
|            0.4 | ndvi       |              138 |            61 |         0.442029 |
|            0.6 | evi        |              138 |            55 |         0.398551 |
|            0.6 | ndvi       |              138 |            55 |         0.398551 |
|            0.8 | evi        |              138 |            50 |         0.362319 |
|            0.8 | ndvi       |              138 |            50 |         0.362319 |

上述敏感性为真实数据质量结果。恢复85/90/95%、水文边界替代方案尚无真实合法事件可比较，状态NOT_RUN；单元测试不替代这些实验。[data_quality_report.md](data_quality_report.md) 给出季节/林型/空间、缺测、面积和单位细节。

## Phase E：修复与测试

F1–F8及投影问题详见 [code_fix_report.md](code_fix_report.md)。生长季覆盖分母修正；未知生长季、不同损失口径、恢复区间/删失、参数统一、掩膜年份追溯、路径配置、预算缓存、独立观测CLI均已接入。未训练大模型或创新模型结构。

| artifact              |   tests |   failures |   errors |   skipped |   passed |   seconds |
|:----------------------|--------:|-----------:|---------:|----------:|---------:|----------:|
| pytest_pre_batch0.xml |      55 |          0 |        0 |         0 |       55 |     1.312 |
| pytest_local.xml      |      60 |          0 |        0 |         0 |       60 |     2.094 |
| pytest_server.xml     |      90 |          0 |        0 |         0 |       90 |    29.816 |

详见 [test_report.md](test_report.md)。统计数不跨重叠测试集合相加。依赖安装不兼容、早期投影验收失败及测试命令错误保留日志，修正后的验收状态独立记录。

## Phase F–G：科学实验的实际状态

| experiment   | status    | reason                                                                                                       |
|:-------------|:----------|:-------------------------------------------------------------------------------------------------------------|
| 2A-E1        | PASS_REAL | actual native-area, dates, units and QA audited                                                              |
| 2A-E2        | BLOCKED   | No downloaded 1981-2000 reference or multi-year pre-event vegetation baseline; UNKNOWN EECU blocks expansion |
| 2A-E3        | BLOCKED   | No downloaded 1981-2000 reference or multi-year pre-event vegetation baseline; UNKNOWN EECU blocks expansion |
| 2A-E4        | BLOCKED   | No downloaded 1981-2000 reference or multi-year pre-event vegetation baseline; UNKNOWN EECU blocks expansion |
| 2A-E5        | BLOCKED   | No downloaded 1981-2000 reference or multi-year pre-event vegetation baseline; UNKNOWN EECU blocks expansion |
| 2A-E6        | BLOCKED   | No downloaded 1981-2000 reference or multi-year pre-event vegetation baseline; UNKNOWN EECU blocks expansion |
| 2A-E7        | NOT_RUN   | No downloaded 1981-2000 reference or multi-year pre-event vegetation baseline; UNKNOWN EECU blocks expansion |

没有取得1981–2000实际参考水分、≥3年前期非干旱植被基准，不能用2005年样本自定参考分布。真实干旱数、有效响应数、恢复率和PF−NF效应均**不可计算**，不是0。所需CSV中的 `record_type=experiment_status` 明确标执行状态；未生成占位drought_events/eco_events文件。5网格有限计划在 [micro_plan.json](micro_plan.json)，最多66个新逻辑请求、2001–2008研究期，仍仅micro_partial；20–30格网全期目标未完成。新增任务须满足用量/有限追加授权门槛。

R1水分—冠层恢复不同步、R2前期状态、R3条件关联均不可判定。EVI/NDVI代表冠层绿度，不能解释为碳损失、死亡或生理恢复；同格网两林型共享ERA5水分暴露，不能推断林型水分不同。未来稳定林主队列是事后选择，存在幸存者偏差；树种、林龄、经营和空间代表性限制仍在。3个格网的质量证据不代表全国森林。

## 阶段验收与继续执行

| gate   | status               | evidence_or_blocker                                                                         |
|:-------|:---------------------|:--------------------------------------------------------------------------------------------|
| 2A-G0  | PASS_REAL            | CVP files/classes/maps/CRS audited; local-only license route                                |
| 2A-G1  | PASS_REAL            | Actual Python project/product/projection queries succeeded                                  |
| 2A-G2  | PASS_REAL            | 3 grids/1 year retrieved and validated; EECU UNKNOWN explicitly recorded                    |
| 2A-G3  | PASS                 | Unified ecology parameters, path/cohort/QA tests; see test_report.md                        |
| 2A-G4  | BLOCKED              | 20–30 grid long-history Micro-pilot not acquired; 5-grid finite plan awaits budget decision |
| 2A-G5  | INSUFFICIENT_SUPPORT | No eligible real drought/canopy event metrics yet                                           |
| 2A-G6  | PARTIAL              | Quality identifies sparse optical coverage; cost/true-event evidence still missing          |

认证不再需要用户操作；无需CVP资产上传或Drive手工回收。目前唯一计算前置操作是提供实际项目EECU用量/时间段，或明确批准固定5格网有限追加，依据规范§2 B2。详见 [acquisition_blockers.md](acquisition_blockers.md)。后续入口：`scripts/run_round2a.py --config configs/real_micro_round2a.yaml --stage micro-submit`；授权scope文件未满足会安全BLOCKED。完成回收后prepare生成 `configs/real_partial5_round2a.yaml`，再用该配置运行events/observe/report。

扩大100–300格网、模型训练和Batch2均未启动。数值EECU外推尚无依据；[round2b_readiness.md](round2b_readiness.md) 给出最小下一步和范围计数假设。官方数据语义来源：[MOD13Q1.061](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD13Q1)、[ERA5-Land daily](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR)、[MODIS球体](https://modis-land.gsfc.nasa.gov/GCTP.html)、[GEE用量](https://developers.google.com/earth-engine/guides/usage)。E1全文未核对，工作定义标E1-inspired。
