# EcoFM-RAG-CF 第一轮实验报告

## 1. 执行摘要

实际交付核验：

| Gate | synthetic_engineering | real_research |
| --- | --- | --- |
| G0 | PASS | PASS |
| G1 | SYNTHETIC_SMOKE | BLOCKED |
| G2 | SYNTHETIC_SMOKE | BLOCKED |
| G3 | SYNTHETIC_SMOKE | BLOCKED |
| G4 | SYNTHETIC_SMOKE | BLOCKED |
| G5 | SYNTHETIC_SMOKE | BLOCKED |
| G6 | NA | BLOCKED |

| tests | failures | errors | skipped | passed |
| --- | --- | --- | --- | --- |
| 63 | 0 | 0 | 0 | 63 |

真实部分数据：{"status": "PASS", "dates": 8, "pixel_observations": 648, "unique_service_cells": 81, "accepted_pixel_observations": 206, "complete_research_samples": 0, "scientific_use": "none; version and forest-origin unresolved"}

完整真实主实验仍为 BLOCKED，不以合成 Gate 替代。


运行 `round1_smoke_seed42_27b93caf`；`data_mode=synthetic`。本轮没有获得森林生态科学结论。
所有合成值仅检验工程实现，不能证明 PF/NF 差异、生态记忆、模型先进性或交互规律。
真实完整研究样本仍为 0；公开 MODIS 局部数据仅作为独立 QA 检验。
工作目录：`/mnt/sda/ubuntu/lkx/papers/paper_ope1`。用户更正目录后，旧 paper_lux 研究项目未改动。

| Gate | status |
| --- | --- |
| G0 | PASS |
| G1 | SYNTHETIC_SMOKE |
| G2 | SYNTHETIC_SMOKE |
| G3 | SYNTHETIC_SMOKE |
| G4 | SYNTHETIC_SMOKE |
| G5 | SYNTHETIC_SMOKE |
| G6 | NA |


| stage | status | elapsed_seconds |
| --- | --- | --- |
| preflight | PASS | 1.32586 |
| acquire | PASS | 0.00861686 |
| prepare | SYNTHETIC_SMOKE | 1.05222 |
| events | SYNTHETIC_SMOKE | 27.9643 |
| split | SYNTHETIC_SMOKE | 68.3168 |
| fit | SYNTHETIC_SMOKE | 78.4312 |
| retrieve | SYNTHETIC_SMOKE | 9.28391 |
| scenario | SYNTHETIC_SMOKE | 43.1616 |
| evaluate | SYNTHETIC_SMOKE | 191.795 |


## 2. 复现信息

配置、代码及输入哈希、seed、命令、资源和逐阶段耗时见 `manifest.json`、`config_resolved.yaml`。
Python/依赖/设备见 `data/environment.json` 和 `data/requirements-actual.txt`，安装过程与失败重试见项目 `reports/`。
官方 Moirai 权重：Salesforce/moirai-1.1-R-small；非商业 CC BY-NC 4.0；Uni2TS 2.0.0 代码 Apache-2.0。
CPU torch 2.4.1 下载索引 TLS EOF 后，单独环境使用现有 torch 2.8.0 进行声明的兼容性验证，超出 Uni2TS 声明的 torch<2.5 范围；实际加载和推理证据独立保存。
参考文献实际查阅范围、源码版本/哈希、论文映射与未实现部分见 `docs/literature_mapping.md`。
本项目未实施原版 TS-RAG ARM、DoFlow 因果流；EVI 条件模拟不同于 E1 月度 MPDD 模型；EVI 不等于 NPP/GPP 或真实生理恢复。

## 3. 数据与生态事件

实际数据数量：`{"grids": 12, "forest_samples": 24, "daily_rows": 175320, "eco_slots": 11040, "first_date": "1981-01-01 00:00:00", "last_date": "2020-12-31 00:00:00"}`。
合成生成公式、虚拟坐标与 PF/NF 零作用设置保存在 manifest；参考期 1981–2000、研究期 2001–2020。
真实产品获取证据见 `data/source_manifest.csv`、项目 `data/manifests/public_downloads.json` 和 `reports/data_acquisition_blockers.md`。
QA、逐年/林型/块有效率见 `data/quality_report.csv`；基准、恢复删失和无损失状态逐事件保留。
样本剔除原因：`{"insufficient_common_history_or_horizon": 20, "target_crosses_split": 30}`。
事件统计：`{"('FD', False)": 111, "('SD', False)": 54}`。

## 4. 划分和泄漏审计

T 协议训练目标至2012、验证2013–2015、测试2016–2020；所有目标窗口完整落入划分。
同网格 PF/NF 保持同组；检索仅训练事件且 donor.response_end < query.origin。
预算选择与窗口清单在模型拟合前固定；目标 QA 只参与资格与评价，不进入预测输入。
实际划分：`{"test": 96, "train": 384, "val": 64}`；S 协议：`{"status": "INSUFFICIENT_SUPPORT", "blocks": 6, "required": 10}`。
未来 EVI/NDVI/QA/响应标签修改测试、donor 排除和实际失败证据见 `reports/leakage_audit.md`、pytest 日志。
空间测试不足时没有用随机像元划分冒充区域外推；ST 未运行。

## 5. 基础模型与 EcoRAG 结果

完整结果见 `tables/model_metrics.csv`、`ablation_metrics.csv`、`history_length_metrics.csv`（如执行）、`validation_selection.csv`。
主比较使用相同目标掩膜，覆盖率分母保留；MAE 包含 pooled、窗口和样本宏平均；极端阈值仅训练水文事件确定。
Moirai 的真实概率输出单独保留，EcoRAG 仅输出点预测，不复制 FM 区间。
检索状态：`{"status": "PASS", "selected_records": 2951, "train_library_size": 58, "threshold": 0.7217010287861509, "threshold_training_queries": 48, "base_model": "A3_Moirai", "selected_lambda": {"random": 0.75, "sequence": 0.75, "full": 0.75, "minus_history": 0.75, "minus_drought": 0.75}}`。
所有合成模型数值均为 SYNTHETIC_SMOKE，不能与真实论文性能比较。

| model | status | mae | rmse | macro_anomaly_mae | coverage | n_windows | supported_window_fraction |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0_Seasonal | SYNTHETIC_SMOKE | 0.0426163 | 0.0543516 | 0.140186 | 1 | 96 | NA |
| A1_XGBoost | SYNTHETIC_SMOKE | 0.0226876 | 0.0296741 | 0.0763652 | 1 | 96 | NA |
| A2_BiGRU | SYNTHETIC_SMOKE | 0.0358487 | 0.0445117 | 0.120108 | 1 | 96 | NA |
| A3_Moirai | SYNTHETIC_SMOKE | 0.0747483 | 0.0925459 | 0.266734 | 1 | 96 | NA |
| B2_Random | SYNTHETIC_SMOKE | 0.0599932 | 0.0758566 | 0.212108 | 1 | 96 | 0.583333 |
| B3_Sequence | SYNTHETIC_SMOKE | 0.0609368 | 0.0768453 | 0.216143 | 1 | 96 | 0.583333 |
| B4_Full | SYNTHETIC_SMOKE | 0.0610098 | 0.0771038 | 0.216494 | 1 | 96 | 0.583333 |
| B5_NoHistory | SYNTHETIC_SMOKE | 0.0608586 | 0.0771507 | 0.216298 | 1 | 96 | 0.583333 |
| B6_NoDrought | SYNTHETIC_SMOKE | 0.0618741 | 0.0780702 | 0.219923 | 1 | 96 | 0.583333 |
| A5_EcoRAG_only | SYNTHETIC_SMOKE | 0.0429863 | 0.0550669 | 0.141508 | 1 | 96 | 0.583333 |
| A6_Moirai_EcoRAG | SYNTHETIC_SMOKE | 0.0610098 | 0.0771038 | 0.216494 | 1 | 96 | 0.583333 |


实际合成工程结果（仅此生成过程，不是森林性能或科学证据）：XGBoost 的误差低于 Moirai；EcoRAG 未超过同一安全候选集的随机检索。本轮没有证明基础模型或生态距离的额外价值，负结果完整保留。

| model | mae | rmse | macro_anomaly_mae | coverage | supported_window_fraction |
| --- | --- | --- | --- | --- | --- |
| A0_Seasonal | 0.0426163 | 0.0543516 | 0.140186 | 1 | NA |
| A1_XGBoost | 0.0226876 | 0.0296741 | 0.0763652 | 1 | NA |
| A2_BiGRU | 0.0358487 | 0.0445117 | 0.120108 | 1 | NA |
| A3_Moirai | 0.0747483 | 0.0925459 | 0.266734 | 1 | NA |
| B2_Random | 0.0599932 | 0.0758566 | 0.212108 | 1 | 0.583333 |
| B3_Sequence | 0.0609368 | 0.0768453 | 0.216143 | 1 | 0.583333 |
| B4_Full | 0.0610098 | 0.0771038 | 0.216494 | 1 | 0.583333 |
| B5_NoHistory | 0.0608586 | 0.0771507 | 0.216298 | 1 | 0.583333 |
| B6_NoDrought | 0.0618741 | 0.0780702 | 0.219923 | 1 | 0.583333 |
| A5_EcoRAG_only | 0.0429863 | 0.0550669 | 0.141508 | 1 | 0.583333 |
| A6_Moirai_EcoRAG | 0.0610098 | 0.0771038 | 0.216494 | 1 | 0.583333 |


### 5.1 补充接口与等信息对照审计

官方内部归一化会中心化广播常量通道。实际改变 forest_code/海拔/坡度后，预测平均绝对变化为 0.0009069320512935519，最大变化为 0.015526384115219116。这只是数值敏感性，**不能证明可靠的静态语义编码**，也不是森林类型生态效应。为避免信息量误解，另训练相同窗口、动态信息相同且去掉静态数值的 XGBoost/Bi-GRU，结果如下（全部 SYNTHETIC_SMOKE）：

| model | mae | rmse | coverage |
| --- | --- | --- | --- |
| A1_XGBoost_no_static | 0.0226871 | 0.0296744 | 1 |
| A2_BiGRU_no_static | 0.0365893 | 0.0453987 | 1 |
| A3_Moirai | 0.0747483 | 0.0925459 | 1 |

完整补充实验及独立代码哈希见 reports/static_information_audit.json、reports/run_static_information_audit.py 与对应 artifacts/synthetic/static_information_audit_*。此限制需要真实数据和专门静态编码验证后解决。

主 model_metrics.csv 中 supported_* 字段为**各 split 的全局支持率**；精确 PF/NF×FD/SD 和事件/非事件支持率见 reports/support_coverage_by_stratum.csv，不能将重复的全局数字当作细分支持率。参数/实际耗时/可测峰值见 reports/model_resource_usage.csv，未测量项保留 NOT_MEASURED。

本轮未计算 CRPS 和时间相关的情景差异区间，不以逐点预测区间冒充。

## 6. 科学观测结果

`tables/science_results.csv` 保存 C1–C7 的实际状态、配对差、块 bootstrap 区间、恢复删失和可行回归。
同一 hydro_event_id 的 PF/NF 水文暴露不重复计数；配对比较仅为条件关联。
主科学终点固定为12槽累计相对 EVI 损失，同时保留绝对损失检查分母耦合。
未恢复者不填成窗口终点；已恢复者区间统计仅描述该子集。未对区间删失数据错误使用普通 Kaplan-Meier。
真实 RQ1–RQ3：BLOCKED，证据不足。合成回归和配对统计不具有森林生态解释。

## 7. 动态情景模拟

`scenarios/scenario_manifest.parquet` 保留 CF0/1/2/4 支持和拒绝原因；实际轨迹与 delta 保存于 scenario_trajectories。
CF0 重复要求相同批次、固定随机种子下数值完全相等。情景使用固定 anchor 基准。
CF1 联合替换气象与水分；CF2 替换完整历史块。跨网格百分位转移无可靠重算时拒绝。
共同支持不足的 CF4 不计算交互；真实四组描述性分析不会冒称同一 anchor 反事实。
这些结果是模型条件轨迹差异，不是识别出的因果效应。样本抽样区间与模型情景不确定性不混用；未估计的情景区间保持缺失。

| contrast_id | scenario_status | records |
| --- | --- | --- |
| CF0 | SYNTHETIC_SMOKE | 24 |
| CF1 | UNSUPPORTED | 12 |
| CF2 | SYNTHETIC_SMOKE | 10 |
| CF2 | UNSUPPORTED | 7 |
| CF4 | UNSUPPORTED | 12 |

## 8. 鲁棒性与局限

恢复85/90/95%阈值和两种干旱斜率定义在可运行数据上分别重算；定义变化未重训模型的表格明确标为描述敏感性。
历史23/46/69槽在共同69槽历史清单比较，若执行失败保留实际状态和日志。
Synthetic grids=12、Bi-GRU最多3 epoch、XGBoost最多40树属于有界工程 smoke 预算，不等于真实 pilot 研究预算。
真实数据缺失、MODIS集合版本未核实、再分析水分代理、遥感合成日期精度、未观测混杂、森林图年份合法性都限制解释。
Moirai 预训练包含 climate/nature 数据域；不能保证其原训练库无目标区域相关时序，具体重叠未知。
代码单元测试不能替代认证导出、完整真实数据契约和独立外推验证。

## 9. 下一步研究决策

| 判断 | 当前证据 | 决策 |
|---|---|---|
| 数据支撑事件级生态响应 | 完整真实样本0 | 优先提供CVP及气象/遥感覆盖；暂不扩大样本 |
| FM有额外价值 | 只有合成适配/推理检验 | 不作价值判断；首先跑真实micro-pilot公平对照 |
| EcoRAG有创新支持 | 只有合成覆盖与消融 | 不进入ARM；先核验真实历史库支持 |
| RQ1恢复解耦 | 无真实事件队列 | 无法判断；核验真实QA/删失后再研究 |
| RQ2历史信息 | 合成共同窗口测试 | 无法推断生理生态记忆 |
| RQ3交互 | 四组合支持可能不足且无真实数据 | 保留拒绝结果，不放宽阈值制造效应 |
| 动态情景可靠性 | 工程恒等/拒绝测试 | 限于方法探索；不声称DoFlow因果识别 |

## 10. 实际复现指令

```bash
cd /mnt/sda/ubuntu/lkx/papers/paper_ope1
export CUDA_VISIBLE_DEVICES=2 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
.venv/bin/python -m pytest -q
.venv/bin/python -m ecofm.cli run --config configs/smoke.yaml --resume
.venv/bin/python -m ecofm.cli run --config configs/real_pilot.yaml --resume
```

真实输入放在 data/processed/real/{samples,hydro_daily,eco_series}.parquet，必须带真实source_id、data_mode和验证过的地理/时间/单位元数据。
先使用 scripts/export_gee.py 和 scripts/prepare_real.py 检查数据，不把公开未分类 MODIS 片段伪装为完整样本。
待人工操作的准确来源、产品和文件路径见 reports/data_acquisition_blockers.md。原始文件不覆盖。
每次配置/代码/输入/权重revision变化产生不同缓存键；可按CLI阶段恢复；失败 traceback 保留在 artifacts/.../logs。

## 交付索引与未完成事项

- 总测试报告：reports/test_report.md。
- 数据质量：reports/data_quality_report.md。
- 真实数据阻塞：reports/data_acquisition_blockers.md。
- 逐项执行矩阵：reports/p0_compliance.csv。
- 完整合成产物：/mnt/sda/ubuntu/lkx/papers/paper_ope1/artifacts/synthetic/round1_smoke_seed42_27b93caf。
- 真实状态/部分QA产物：/mnt/sda/ubuntu/lkx/papers/paper_ope1/artifacts/real/round1_real_pilot_seed42_59d75b2c。
- 本轮首次报告序列化失败已修复，失败 traceback 未删除；最终代码使用新哈希重新运行。
- 仍需真实CVP文档/栅格、合法地图年份和原始面积校验、GEE项目或等价ERA5/MODIS/SRTM数据。
- 真实导出/导入和S模型性能未经实际数据验证，不能把代码存在当成通过G1/G6。P1/P2未运行。
