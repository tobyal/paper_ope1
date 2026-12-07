# Stage 1C：全国森林生态研究数据集已验收冻结

截至 **2026-12-07 14:56（北京时间）**，服务器数据集 `final_research_dataset_v1` 的权威状态为 **`FINAL_DATASET_READY` / `frozen=true`**。最终验收通过，未开展科学实验或大模型训练。

覆盖 31,837 个 ERA5 原生 0.1° 网格、47,539 个历史森林类型组合；1981–2020 气象数据 465,138,570 条网格日记录，2003–2020 生态数据 828 期、39,362,292 条记录，火灾 242 月；2014 年 GPP 同版本修复 46 期已完成。处理日历完整不等于所有源观测无缺测，原生 QA、缺测及覆盖限制均保留。D5 按最终决策不采用。

- [最终报告](reports/stage1c_final_report.md) · [就绪说明](reports/final_dataset_readiness.md)
- [数据质量报告](reports/final_data_quality_report.md) · [已知限制](reports/final_dataset_limitations.md)
- [全国覆盖](reports/national_data_coverage.md) · [数据可用性评估](reports/stage1c_data_availability_assessment.md)
- [冻结状态](data/metadata/final_dataset_v1/dataset_version.json) · [验收凭据](data/metadata/final_dataset_v1/final_acceptance_audit.json)
- [变量字典](data/metadata/final_dataset_v1/variable_dictionary.yaml) · [已发布分区清单](data/metadata/final_dataset_v1/published_partition_inventory.csv)
- [发布范围、复现环境与完整清单位置](docs/stage1c_repository_publication.md)

正式数据位于服务器 `/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1/data/processed/final_research_dataset_v1`。此 Git 仓库不包含原始栅格或研究数据表；克隆仓库不会取得完整数据集。认证留在各执行环境的标准凭据存储中。

服务器冻结代码、配置和报告按原字节发布；当前 README、Git 忽略规则及发布说明是本次交付新增的导航，不改变冻结的研究数据、处理身份或数值结果。冻结后的 v1 不应重跑写入型生产/报告脚本；后续变更需新版本与独立输出目录。下文 Stage 1A/1B 内容及旧进度报告均为历史快照。

---

# Stage 1B Revised：流式森林生态研究数据

当前以 `docs/stage1b_revised_task.md` 为最新规范，增量扩展已有工程。已验证原始数据全部保留。D1 为 CVP 七期 1 km 地图；旧 D1 已弃用。D2/D3/D4 使用原生读取、严格 QA、森林面积交叠和按年分区的结构化存储，不再启动大规模原始遥感归档。

实际进度和验收见 [Stage 1B Revised 报告](reports/stage1b_revised_report.md)、[逐格日历覆盖](reports/continuous_research_data_coverage.csv)、[运行与恢复说明](docs/stage1b_streaming_operations.md)。D1 迁移、D5 候选核验、真实 A/B 对照及测试均有独立证据；完整长期覆盖以报告中的实际日历为准。

以下为保留的工程背景；冲突处以最新规范和报告为准。

# Forest Ecosystems — Stage 1B 数据建设

在现有项目中执行 [Stage 1B 规范](docs/stage1b_task.md)。原始数据位于 `F:/codex_data/forest_ecosystem_stage1/data/raw`，本机 `data/raw` 为其目录链接。Git 不包含原始数据或认证文件。

Active D1 已迁移为 CVP v1.0 的七期 1 km 产品：天然林=2，人工林=33，NoData=-128 为未知/未映射。原始说明与本地 ZIP 哈希重新验证；原生栅格独立保留，不按不同年份数组索引堆叠。旧 31 年 Zenodo 图只以 D1_legacy/DEPRECATED 保留，不删除、不再下载、不用于科学分析。

Stage 1A 历史快照在 `reports/history/stage1a_ee594c2/` 和 `data/metadata/history/stage1a_ee594c2/`。Stage 1B 目标是基于历史 CVP 森林并集选择小范围区域，并获取完整长期观测；不训练模型、不识别干旱、不计算恢复指标。

- [D1 迁移报告](reports/d1_migration_report.md)
- [数据获取报告](reports/data_acquisition_report.md)
- [产品语义](docs/product_semantics.md)

运行环境仍为 `E:/codex_projects/paper_ope1/EcoFM-RAG-CF/.venv_round2a/Scripts/python.exe`。GEE 使用现有本机授权及 `myproject-516718`，不复制凭据。80 GiB pilot 预算和 40 GiB 磁盘保留量不变，全国只做森林相交规划。
