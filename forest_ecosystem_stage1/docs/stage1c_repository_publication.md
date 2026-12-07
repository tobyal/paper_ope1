# Stage 1C Git 发布说明

本提交发布全国数据集建设代码、冻结报告、测试记录和精简数据清单。数据于 2026-12-07 14:56（北京时间）验收冻结；Git 发布本身没有重新下载、处理、插值或改变研究范围。

## 内容与来源

`scripts/`、`tests/`、`configs/`、原有 `docs/` 均来自正式服务器。176 个对应文件与服务器冻结文件清单的 SHA-256 一致；`requirements-stage1c.txt` 另与服务器文件核对。57 份冻结报告原样保留。`.gitignore`、README、本说明和发布清单是交付层新增或更新的文件，不伪称属于原冻结代码归档。

`data/metadata/final_dataset_v1/` 保存权威状态、验收记录、变量字典、研究边界、产品登记、分区目录和覆盖/缺测汇总。`dataset_version.json` 的哈希绑定验收记录和校验清单。它描述服务器已完成的数据集，不表示 Git 克隆包含完整观测数据。旧的 `availability_review_required.json`、中途报告及既往故障记录是保留的历史证据；以最终权威状态和最终报告为准。

## 完整数据与大清单

正式服务器项目：`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1`。

- 正式研究数据：`data/processed/final_research_dataset_v1/`。
- 原始数据：`data/raw/`，保留原来源与文件校验记录。
- 完整来源、处理及冻结文件清单：`data/metadata/final_dataset_v1/` 中的 `source_provenance.jsonl`、`processing_manifest.jsonl` 和 `frozen_file_inventory.jsonl`。
- 冻结代码、配置、报告归档也保留在服务器。上述大文件的精确大小与 SHA-256 见 [服务器归档索引](../data/metadata/final_dataset_v1/server_only_artifact_index.json)。

Git 不上传原始遥感文件、Parquet 观测表、认证文件、密钥、签名 URL、环境目录、运行缓存或逐请求日志。完整冻结清单中的服务器文件引用原样保留；无法在纯 Git 克隆中验证未随仓库发布的数据文件。已有 Stage 1A/1B 和 Round 1/2A 历史记录不删除。

## 验证与使用限制

最终验收核验 6,925 个已发布分区、828 期生态数值、204,434 个来源/检查点载荷；冻结清单包含 415,580 个文件。57 份报告和 197 个元数据文件的校验在发布前再次复核。实际测试记录包括全套恢复测试 70 项、超时分类及恢复测试 14 项、最终验收测试 4 项、可用性审核门控测试 1 项，均无失败；这些套件可能有覆盖重叠，不合计为独立测试数。此次 Git 交付未重新运行科研任务，额外检查了全部发布 Python 文件语法、文件哈希和凭据模式。

Python 环境为服务器 Python 3.12.16；依赖入口为 `requirements-stage1c.txt`，实际版本见 [冻结环境](../data/metadata/final_dataset_v1/frozen_execution_environment.json)。`configs/server_runtime.yaml` 和 `server_path_map.json` 是原执行机器配置；在其他主机使用前应设置适合该环境的路径与合法认证。不要把原服务器代理配置当作其他机器的可用代理。

D5 明确不采用，54 项区域覆盖预警及源缺测保留。数据就绪并不保证后续某一事件窗口或假设检验的样本充分；完整限制见 [限制报告](../reports/final_dataset_limitations.md)和[数据可用性评估](../reports/stage1c_data_availability_assessment.md)。本次仅完成数据建设与验收，未开展新科学实验或模型训练。
