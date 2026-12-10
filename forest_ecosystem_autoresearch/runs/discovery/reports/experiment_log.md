# 实验日志

运行阶段 `discovery`，随机种子 281240。

逐进程命令、资源、代码 SHA-256、数据版本、时间及退出码记录于 `../../../logs/*_attempts.jsonl`。先导使用预登记哈希选取的空间块，先验证真实数据关系和程序。区域映射旧调用在任何先导结果产出前修复。随后按固定协议扩大到全国发现区，保留空间及时间确认集。

- R01-00 权限、冻结完整性与协议登记 · PASS · `registration.json; split_registry.parquet`
- R01-01 首次试跑 · 失败，区域映射残留旧函数调用，科学计算前退出 · `logs/hydro_pilot.log`
- R01-02 区域映射修复和水文候提取 · PASS · `logs/hydro_pilot_retry1.log; hydro_events.parquet`
- R01-03 真实配对基线与 QA 样本流 · PASS · `ecology_observation_flow.csv; ecological_response_events/`
- R01-04 区域、替代参考、2014 年剔除及空间区间 · PASS · `paired_effect_sizes.csv; finding_registry.csv`
- R01-05 独立时空确认 · RESERVED · `split_registry.parquet; protocol.json`
- R01-06 模型训练、GLDAS、SIF 分林型 · NOT_RUN · `本轮优先保留低成本观测证据`

复现入口为 `python -u launch.py all`。正式冻结数据为只读输入。
