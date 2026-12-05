# Stage 1B Revised 测试记录

更新：2026-12-05T13:55:36.921065+00:00

实际 pytest：31 项，失败 0，错误 0。完整结果 tests_stage1b_revised.xml，日志 logs/stage1b_revised_tests.log。覆盖原始/流式真实数组一致性、比例因子、先像元 EVI 后聚合、GPP 周期单位、窗口缓存身份、QA/NoData、地理森林分组、面积矩、共同支持、历史地图、断点恢复、来源关联、临时清理边界、真实日历要求和最终分区损坏恢复。数值夹具只在 pytest 临时目录，不进入研究数据。

保留第三方 Affine PendingDeprecationWarning；不影响已核验的数值。另有 Pandas 全空列 concat FutureWarning，缺测仍以 NaN/null 保存，没有填零。测试通过不代表长期时空覆盖已经完成。
