# 实验日志与决策记录

全部命令、输出和源码哈希保存在实验服务器。原始日志入口是实验根目录 `logs/`。R01 参考、R02 确认以及 R03 补充分析分别登记，避免把看到结果后选择的对比当成预注册。

| ID | 尝试 | 状态 | 证据（实验根目录相对路径） |
|---|---|---|---|
| R01-00 | 冻结数据、环境和初始协议 | PASS | `registration.json; runs/pilot/reports/data_readiness_and_cohorts.md` |
| R01-01 | 首次代码启动 | FAILED_FIXED | `logs/hydro_pilot.log; logs/hydro_pilot_retry1.log` |
| R01-02 | 代表性真实先导 | PASS | `runs/pilot/tables/report_complete.json` |
| R01-03 | 全国发现区 EVI/GPP 配对及敏感性 | PASS_EXPLORATORY | `runs/discovery/tables/report_complete.json` |
| R01-04 | 同事件旱后线索复核 | EVI_CLUE_NOT_REPRODUCED | `runs/discovery/tables/post_drought_followup_receipt.json` |
| R02-00 | GPP 确认登记、时间迁移与历史桥接 | PASS | `runs/confirmation_r02/registration.json; runs/confirmation_r02/hydro_ready.json` |
| R02-01 | 时间、空间及时空联合独立确认 | DID_NOT_MEET_CONFIRMATION_RULE | `runs/confirmation_r02/complete.json` |
| R02-02 | 观测筛选、季节基线与森林稳定度诊断 | PASS_POST_HOC | `runs/confirmation_r02/diagnostics_complete.json` |
| R03-01 | 全国历史暴露及双林型资格一致性 | PASS_DESCRIPTIVE | `runs/completion_r03/hydro_complete.json` |
| R03-02 | 已揭盲的非干旱年份同槽对照 | PASS_POST_HOC | `runs/completion_r03/quiet_complete.json` |
| R04-00 | 环境和先期扰动特征首次读取 | FAILED_FIXED | `logs/extension_context.log; logs/extension_context_retry1.log` |
| R04-01 | 同样本条件重建、线性及二次基准 | NO_STABLE_TRANSFER_GAIN | `runs/extension_r04/tables/model_transfer.csv` |
| R04-02 | 空间迁移温度条件与 EVI/GPP 同槽检验 | MIXED_EXPLORATORY | `runs/extension_r04/tables/proxy_weather_associations.csv` |
| R04-03 | 严格 FD 规则、旱后恢复删失、三阶段轨迹 | DEFINITION_SENSITIVE_RECOVERY_UNIDENTIFIED | `runs/extension_r04/reports/extension_report.md` |
| R04-04 | 文献取舍、复现清单与 17 项测试 | PASS | `runs/extension_r04/reports/literature_to_experiment.md; logs/extension_tests.log` |
| R04-05 | 神经网络、GLDAS、林型 SIF、反事实机制 | NOT_RUN_SCOPE | `没有稳定模型增益或可验证的外部观测支撑，可选范围见总报告` |

原任务说明、完整源码与输入摘要在实验根目录。17 项测试覆盖事件边界、候内时间支持、基线泄漏、效应判定、旱前与旱中配对、非干旱对照的区间和复合槽。新增测试核查模型网格权重、持续复水规则和恢复删失。R02 另抽查九个真实事件的 GPP 计算并与落盘结果一致。

在实验根目录设置单线程 BLAS 后，依序使用 `launch.py all`，`confirmation_hydro.py`，`confirmation_gpp.py prepare`，`confirmation_gpp.py outcomes`，`confirmation_report.py`，`confirmation_diagnostics.py`，`completion_hydro.py` 与 `completion_placebo.py` 复查前三轮。扩展使用 `extension_context.py`，`extension_analysis.py metrics|recovery|trajectories` 三个模式，`extension_definition.py`，`extension_proxy.py` 和 `extension_report.py`。`completion_delivery.py` 根据已有回执重建总报告、登记表及哈希索引。
