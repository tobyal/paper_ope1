# Forest Ecosystems AutoResearch：全国森林生态探索与独立确认

本轮已于 **2026-12-11 00:07（北京时间）**完成。使用 Stage 1C v1 冻结真实数据，完成全国水文统计、EVI/GPP 配对发现、独立时空验证及文献引导的自主扩展。GPP 旱中差异没有达到预登记的独立复现标准；六种条件模型比较未显示稳定的迁移增益。

- [最终研究报告](runs/completion_r03/reports/autoresearch_report.md) · [母论文可比重做](runs/completion_r03/reports/seed_paper_adapted_replication.md)
- [独立确认报告](runs/confirmation_r02/reports/confirmation_report.md) · [自主探索与模型](runs/extension_r04/reports/extension_report.md) · [论文与实验取舍](runs/extension_r04/reports/literature_to_experiment.md)
- [实验与发现登记](runs/completion_r03/tables/experiment_registry.csv) · [完整发现表](runs/completion_r03/tables/finding_registry.csv) · [产物索引](runs/completion_r03/tables/artifact_index.csv) · [最终回执](runs/completion_r03/final_receipt.json)
- [Git 交付范围与复现说明](publication.md)

Git 发布包含可核查的源码、协议、四轮报告、图和汇总表。完整事件级数据、逐事件预测、请求和运行日志以及冻结输入仍存放于研究服务器。下方为原始工程入口。

---

# Forest Ecosystems AutoResearch

本实验使用 Stage 1C 冻结版 v1，在独立目录构建 1991–2014 水文暴露和 2003–2014 同网格干旱事件 EVI/GPP 配对。时空留出见 `protocol.json` 和服务器的 `split_registry.parquet`。观测、事件表、缓存和统计在服务器保存。

正式实验根目录为 `/mnt/sda/ubuntu/lkx/papers/paper_ope1_forest_autoresearch_20261210`。冻结输入的路径和版本核查在 `common.py`，亦可通过 `FOREST_STAGE1C_ROOT` 配置同版冻结输入。运行使用 Python 3.12.16、NumPy、pandas、PyArrow、matplotlib、psutil。建议保持底层 BLAS 单线程。

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest -v test_protocol
python -u ecology.py prepare
python -u launch.py all
```

`ecology.py prepare` 验证并缓存发现区实际观测字段，`launch.py` 按阶段运行并复用完成回执。修改科学协议或已用输入后，应在独立实验目录重新运行。服务器实验日志和逐步退出状态在 `logs/`，结果在 `runs/pilot/` 和 `runs/discovery/`。每阶段 `reports/autoresearch_report.md` 与 `tables/finding_registry.csv` 记录对应证据范围。
