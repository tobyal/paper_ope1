# Round 2 运行日志索引

- P0 对上轮 362 项结果核验哈希。初始运行遇到脚本换行转义问题，修复后审计及 17 项旧测试通过，独立源表计算记录于 logs/P0 下的任务日志和 runs/P0。
- V3 初次构建在年底跨年 EVI 原生观测期检查处失败。重试从已有检查点继续，读取合法下一年天气段。2020 年末缺少后续天气支持时保留缺失。初次和重试日志均保留。
- 旧 GPP 事件基线在原队列独立重训并逐模型对照。差异的数值校验容差为 1e−10。T1 非线性桥接结果与新增全国时序结果分开记录。
- 用 24 个网格、四层水文数据中的 14,621 个真实候选核对编译版事件扫描器。边界、状态和事件类别逐项一致，速度、亏缺和最大降幅通过数值比较。新编译任务先写独立检查点，再由专用程序检验发布条件。
- 服务器持久任务采用独立日志。模型停训或新配置出错时保留权重、曲线和错误日志。试跑及单折开发证据不会自动登记为完整模型任务。
- 确认集审计只读 2015–2016 生态文件页脚及覆盖元数据。主冻结数据始终以原路径只读挂接。本轮未创建新的确认结果。

各模块实际开始、退出与可重现命令保存在 logs、runs/_jobs 和 experiment_status.csv。阶段哈希快照通过 scripts/progress_audit.py 更新。

## 续跑与复现入口

以下命令在服务器 Round 2 目录执行，Python 使用运行日志中冻结的虚拟环境。每个模块有续跑用的真实年度、配置或模型回执，汇总程序从落盘产物读数。较早的 44 项精确回执沿用，新增结果与其分别保存在对应目录。

| 环节 | 主要复现入口 | 对应续跑日志 |
| --- | --- | --- |
| A | python -m src.hydro_resume | logs/resume/a_resume.log |
| B、C、H | python -m src.observation_resume dry_reference / joint / pair，每次一个模式 | logs/resume/bch_dry_reference.log、bch_joint.log、bch_pair.log |
| B、D | python -m src.cover_and_harmonic harmonic / cover | logs/resume/b_d_harmonic.log、b_d_cover.log |
| C、E、G | python -m src.conditional_resume cross / same / repeated | logs/resume/ceg_cross.log、ceg_same.log、ceg_repeated.log |
| D | python -m src.heterogeneity_resume panel / event，后接 evi / gpp 和 pair / individual | logs/resume/d_pairs.log、d_individual.log |
| E、F | python scripts/run_history_queue.py，使用预先计算的起报日前历史数据 | logs/resume/e02_f08_queue_gpu0.log、e02_cpu_parallel.log、各配置的训练日志 |
| F T1 | python -m src.event_benchmark，后接具体模型家族 | logs/resume/t1_extended.log |
| F T2/T3 | python -m src.common_transfer --task T2 --family tabular，或选 T3、neural；年度检查点按角色存放 | logs/resume/f_common_neural.log、f_common_tabular.log、f_t2_tab_*.log |
| F 各开发折 | python scripts/launch_sequence.py --mode spatial_remaining --concurrent 4 --cpu-only；python scripts/tabular_dev_remaining.py | logs/resume/f_spatial_neural.log、f_tabular_additional.log |
| F09 | python -m src.retrieval_opened --task T2 --device cuda:0，T3 另跑 | logs/resume/f09_opened.log、f09_t3_parallel_gpu2.log |
| F 分层 | python -m src.stratified_score --task T3，T2 另跑 | logs/resume/f_strata_t2.log、f_strata_t3_retry.log |
| G | python -m src.explain_resume attribution / scenarios；python -m src.g_temporal_occlusion 后接信息组 | logs/resume/g_attribution.log、g_scenarios.log、g_temporal_ablation.log |
| E04、G04 | python -m src.lag_and_placebo lag / quiet / product | logs/resume/g_e_lag.log、g_e_quiet.log、g_e_product.log |
| H | python -m src.sensitivity_resume event / panel | logs/resume/h_event.log、h_panel.log |
| 总验收 | python scripts/synthesize_round2.py；python scripts/itemized_resume_audit.py；python scripts/write_round2_reports.py --finalize | logs/resume/final_protocol_tests.log，以及 200 项逐条回执 |

T2 开发折基线重评从既有逐样本预测按网格、起报日、提前量和四个原生终点精确重建，并逐值对照共同标签。T2 新迁移按 6 个互斥的角色与年度分区保存。历史模型缓存只包含按其当前历史策略已许可的特征，新增流程使用同一窗口的 64 个训练起报点进行缓存与直接计算的逐值测试。引用和逐任务验收有对应输入的路径、字节数及可用哈希。

分层评价的首次实现对观测事件持续期设置了过紧的整数检查，遇到真实跨年低水情形后移除该人为上限，继续保留原始持续期和完整剂量。失败与重试日志均留存。历史时间顺序安慰剂只重排起报日前的历史行；截止日期、预测目标和空间划分原样保留。
