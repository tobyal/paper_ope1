# AutoResearch Git 交付说明

## 范围与定位

R01 至 R04 的源码、实验协议、证据摘要、报告、图和统计汇总发布在本目录。Stage 1C v1 是原研究的唯一主输入，状态和版本见 [冻结回执](../forest_ecosystem_stage1/data/metadata/final_dataset_v1/dataset_version.json)。确认、诊断与补充探索的证据角色分别保留。研发过程中的负面结果和失败修复记于 [实验日志](runs/completion_r03/reports/experiment_log.md)。

正式实验根目录位于服务器 `/mnt/sda/ubuntu/lkx/papers/paper_ope1_forest_autoresearch_20261210`，原始冻结数据位于服务器 `/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1` 的数据目录。Git 克隆只含文档、工具与统计汇总。事件级 Parquet、逐事件预测、执行缓存和完整运行日志均留在服务器。发布文件排除了认证材料和签名 URL。读者可由 [产物索引](runs/completion_r03/tables/artifact_index.csv) 定位科学证据，并用其 SHA-256 校验实际取得的文件。索引中的服务器相对路径有意保留，部分文件没有随 Git 发布。

## 运行与校验

服务器的实际包版本见 [环境快照](implementation_snapshot.json)。项目源码直接使用已验收的数据目录，也可通过 `FOREST_STAGE1C_ROOT` 指定同一冻结版本的只读数据根。运行命令和顺序见 [实验日志](runs/completion_r03/reports/experiment_log.md)。重跑时使用独立实验副本，按照先导、发现、登记、留出确认、事后诊断的顺序执行。仓库保留源协议、留出规则和回执供审计，不需要 Git 用户重新使用已打开样本来确认结果。

```bash
cd forest_ecosystem_autoresearch
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m unittest -v test_protocol test_confirmation test_completion test_extension
```

原始报告、协议、表和图与服务器完成回执的字节一致。根目录与项目 README、Git 忽略规则、本页及发布清单属于交付层更新。
