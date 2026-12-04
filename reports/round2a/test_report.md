# 实际测试记录

| artifact              |   tests |   failures |   errors |   skipped |   passed |   seconds |
|:----------------------|--------:|-----------:|---------:|----------:|---------:|----------:|
| pytest_pre_batch0.xml |      55 |          0 |        0 |         0 |       55 |     1.312 |
| pytest_local.xml      |      60 |          0 |        0 |         0 |       60 |     2.094 |
| pytest_server.xml     |      90 |          0 |        0 |         0 |       90 |    29.816 |

这些测试集合部分重叠，不能把通过数相加作为独立测试总数。第一轮原始 63 项证据保留。本轮完整兼容结果以 `pytest_server.xml` 为准；本机轻量回归以 `pytest_local.xml` 为准。合成数组/fixture 仅为 SYNTHETIC_SMOKE，不充当森林科学结果。

覆盖：生长季/未知分母、日期重叠、恢复阈值及负差、逐槽掩膜、独立 QA、单位和缺测、共享水文去重、路径、zip 安全、原生格点、授权和预算门槛、独立 CLI 不导入模型、回顾队列不能进入前瞻协议。原63项保留，未删除或降低断言。

真实缓存回放：`batch0_acquisition_summary.json` 的5项均为 CACHED_VERIFIED；只核对元数据及文件哈希，没有重复导出。最终地理依赖环境下 Batch 0 本地重验为 PASS_REAL。曾误用两个不存在的测试文件名，未运行测试的错误日志保留为 `pytest_local_invocation_error.log`，修正命令后执行结果见上表。
