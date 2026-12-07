# Stage 1C 执行效率优化

实测快照 UTC：2026-12-07T06:47:03.892006+00:00

优化只改变调度、连接和执行环境；原生 QA、比例因子、空间权重、时间支持及研究边界保留。已验证分区继续使用原处理身份，新增实现另记哈希。

用户确认月度已用 3.33%、剩余 96.67%。这是一条带时间的人工读数，不是实时 API 用量。当前 Cloud Monitoring 403 不阻塞下载；实际配额错误仍触发退避。
[当前账号的 GEE 控制台](https://console.cloud.google.com/earth-engine/configuration?project=myproject-516718&authuser=1)。80% 预警、90% 重新评估；无自动付费升级、无新账号或项目。

## 资源和共享调度

服务器 72 物理核 / 144 逻辑线程；可用内存 444.9 GiB；磁盘余量 234.0 GiB。
当前全项目交互式 GEE 上限 2，PC Range 上限 32，重 CPU 计算上限 4；每 300 秒复核。GEE/PC 请求速率分别限制为 20/24 次每秒，交互式并发上限 32。批任务独立，本次未创建批任务。
初始可重新分配 CPU 容量实测约 82.2 核；最近采样本项目约消耗 1.3 核，1 个进程各至少占用半个核。项目 Python 进程数 5。STAC 已观测峰值并发 1，COG Range 稳定阶段峰值 32。
D2 按互不重叠的原生空间块调度；D4 修复与 D6 同时推进且共享 GEE 限流。D3/D4 复用瓦片资产句柄，D8 与其共享 PC 限流。D7/D9 使用共享 CPU 槽位。底层 OMP/MKL/OpenBLAS/GDAL 线程均设为 1。固定索引、历年源日历和 30 秒存储审计缓存复用。

[Google 官方配额说明](https://developers.google.com/earth-engine/guides/usage)列出的 40 并发、100 requests/s 是默认值；实际项目有效额度未由 API 读取，不将默认值冒充实测。

## 真实生产前后对照

基线 361 秒，优化后去掉启动期的观测窗口 127051 秒。分区大小和空间分布不同，下列倍数为实测窗口吞吐之比，不能直接当作全国完成时间预测。

发布记录包含明确保留的 QA 未通过和自然缺测；吞吐量表示工程校验完成，不等同于有效生态观测数。

| 表 | 基线校验发布行/小时 | 优化后校验发布行/小时 | 实测比值 |
|---|---:|---:|---:|
| climate_daily | 6,436,641 | 11,225,969 | 1.74× |
| hydrology_pentad | 998,963 | 2,257,122 | 2.26× |
| ecological_timeseries | 0 | 1,109,941 | 基线无完成记录 |
| forest_annual_attributes | 0 | 28,287 | 基线无完成记录 |
| disturbance_history | 946,934 | 327,325 | 0.35× |
| sif_validation | 0 | 0 | 基线无完成记录 |

全机平均 CPU：49.9% → 77.2%；最低可用内存：414.6 → 28.8 GiB。CPU 包含其他用户任务，不能全部归因于本项目。
MODIS 已校验原生块/小时：1235.0 → 3834.2。D7 地图/瓦片分区：766.9 → 82.5；D9：10.0 → 0.7。

磁盘读写、网卡发送/接收速率以及各表分区/小时保存在同名 JSON；网卡分开报告，避免重复累计隧道和物理接口流量。

| 设备/接口 | 基线读或接收 MiB/s | 优化后读或接收 MiB/s | 基线写或发送 MiB/s | 优化后写或发送 MiB/s |
|---|---:|---:|---:|---:|
| sda | 5.903 | 2.405 | 0.004 | 0.056 |
| sdb | 2.874 | 3.397 | 3.520 | 2.218 |
| sdc | 0.289 | 0.748 | 0.303 | 0.583 |
| lo | 3.890 | 3.659 | 3.890 | 3.659 |
| eno1 | 3.583 | 2.236 | 0.185 | 0.322 |
| cni0 | 0.003 | 0.003 | 0.002 | 0.002 |
| veth5ec1d86d | 0.003 | 0.003 | 0.002 | 0.002 |
| wt0 | 3.462 | 2.004 | 0.121 | 0.271 |
| ifb-eno1 | 3.583 | 2.232 | 3.583 | 2.232 |
| ifb-wt0 | 3.367 | 1.948 | 3.367 | 1.948 |
| veth715bfcf | 0.002 | 0.002 | 0.001 | 0.001 |
| veth02aa002 | 0.001 | 0.001 | 0.001 | 0.001 |

### 具备科学数据支持的实际记录

下表直接读取已发布数据字段。气象表示七个原始变量齐全，不把保留的物理异常改称 QA 合格；生态同时要求历史森林身份符合条件、严格 QA 后有效面积达到原定 50% 阈值。共同支持单列。
按输出文件原子发布时间选择观测窗口内分区，窗口边缘可能与定时采样的行数差值略有不同。JSON 保留精确窗口、计数和文件清单。

| 窗口 | 表 | 实际支持定义 | 符合记录/小时 |
|---|---|---|---:|
| baseline | climate_daily | source_values_complete | 6,436,641 |
| optimized | climate_daily | source_values_complete | 295,802,576 |
| optimized | ecological_timeseries | evi_sufficient_valid_forest_area | 558,239 |
| optimized | ecological_timeseries | gpp_sufficient_valid_forest_area | 784,445 |
| optimized | ecological_timeseries | joint_evi_sufficient_valid_forest_area | 514,174 |
| after_direct_route | climate_daily | source_values_complete | 344,905,942 |
| after_direct_route | ecological_timeseries | evi_sufficient_valid_forest_area | 801,493 |
| after_direct_route | ecological_timeseries | gpp_sufficient_valid_forest_area | 1,142,436 |
| after_direct_route | ecological_timeseries | joint_evi_sufficient_valid_forest_area | 736,740 |

## 请求、端点及重试

| 服务 | 已记录尝试 | 实测峰值并发 | 成功率 | 重试尝试比例 | HTTP 429 |
|---|---:|---:|---:|---:|---:|
| gee | 10850 | 30 | 99.63% | 0.27% | 0 |
| pc | 754060 | 32 | 99.36% | 0.48% | 0 |

基线未安装逐请求遥测，基线请求成功率及重试率记为未知，不以没有日志推断 100% 成功。优化后表格只统计已接入遥测的操作，操作类型在 JSON 中列明。

[Google 官方端点说明](https://developers.google.com/earth-engine/guides/processing_environments)指出 high-volume 对复杂查询缓存更少，因此实际比较 GPP 原生生产批次，气象复杂集合计算保留 standard。

| 端点 | 同尺寸真实批次 | 中位完成秒 | 每 worker 每分钟成功批次 |
|---|---:|---:|---:|
| standard | 335 | 35.80964031629264 | 1.6806692755474661 |
| highvolume | 17 | 45.265774352476 | 1.1632441618282179 |

### COG 真实生产路径对照

不同的未完成 Range 请求用于路径对照，旧代理进程也有重叠；请求字节和源块不同，不能视为同一任务的随机对照。GEE 路径保持现有已验证代理。

| 路径 | 尝试 | 成功率 | 成功请求平均秒 | 重试比例 |
|---|---:|---:|---:|---:|
| direct_fallback | 103 | 100.00% | 0.517 | 0.00% |
| direct_production | 1661 | 100.00% | 0.643 | 0.00% |
| verified_server_forward | 2428 | 79.78% | 0.998 | 15.24% |

据真实成功率选择服务器直连 COG，代理保留为有限重试后的备选。切换后的独立窗口：{"start_epoch": 1796499911.3597012, "attempts": 737595, "success_rate": 0.9949023515614938, "retry_attempt_rate": 0.003671391481775229, "http_429": 0}。全部失败与早期尝试保留在遥测中。

当前 GPP 端点决策：standard; 决策证据保存在 control.json 的 gpp_endpoint_decision。
全阶段的历史失败和 429 计数保存在 JSON 的 all_phase_request_history；上方请求成功率针对最近一次传输修复后的窗口，未删除早期故障。

## 当前正式队列

| 队列 | 当前实际进度字段 |
|---|---|
| D3_D4 | {"date": "2020-12-26", "verified_blocks": 174, "expected_blocks": 174, "status": "RUNNING"} |
| D6 | {"date": "2020-01-01", "verified_blocks": 174, "expected_blocks": 174} |
| D8 | {"date": "2020-12-01", "verified_blocks": 174, "expected_blocks": 174} |
| D7 | {"completed_tiles": 624, "expected_tiles": 624, "ready_tiles": 0} |
| D9 | {"completed_tiles": 19, "expected_tiles": 19, "ready_tiles": 0} |
| static_downloads | {"completed_files": 662, "expected_files": 662, "verified_files": 662, "blocked_files": 0} |
| GPP_dynamic | {"status": "RUNNING", "new_batches_verified": 305, "pending_jobs": 0, "expected_new_batches": 305, "reused_batches": 391} |
| D6_network_recovery | {"status": "DRIVER_FINISHED_PENDING_DATA_ACCEPTANCE", "attempt": 0, "log": "logs/stage1c_guarded_landcover_1796501098.log"} |
| D2_disjoint_spatial_blocks | {"expected": 34, "completed_1981_2020_blocks": 34, "maximum_active_block_processes": 24} |

端点对照使用互不重复的正式生产任务；含全球限流等待、下载、校验及写入时间。EECU 无可读计量，不从耗时或字节推算。固定月度读数不能证明后续全量工作的具体 EECU 成本。

## 一致性、故障与限制

已验证旧科学函数 AST 一致、旧输出 SHA-256、真实派生变量及五天序列；全局跨进程并发、异常释放、GPP 日历无重复等测试通过。原生 COG 数组 SHA 回归检查通过。
实际测试记录：{"stage1c_all_tests": {"tests": 50, "failures": 0}, "stage1c_runtime_recovery_tests": {"tests": 7, "failures": 0}, "stage1c_missing_run_tests": {"tests": 1, "failures": 0}}。套件间有重叠，不相加为独立测试总数。最近一次全国增量审计校验 6925 个已发布分区；这不是全日历最终验收。证据为对应 XML、真实数组兼容性报告及 national_audit/last_audit.json。
优化启动时 D6 与 COG 读取遇到遥测 SQLite 写竞争；已将生产限流改为独立文件锁、遥测改为逐进程追加日志，数据库仅保留历史证据，并从已有原生块检查点续跑。未改变科学结果。GPP 请求粒度限制为最多 15 日期，避免 16 日期 int32 原生块恰好达到 32 MiB 响应边界；已下载批次按覆盖日期复用。
PC 的早期 429 集中在重复签名请求。已建立受 Unix 0700/0600 权限保护的共享内存签名服务；首次 32 次真实客户端请求仅需 1 次远程签名，复核 32 次请求新增 0 次签名。只在实际过期或实际 403 后刷新；旧在途请求的 403 不能清除已更新的签名。令牌不落盘，Range 与签名分别计量。
GPP 原来采用固定 4 个分片，较短分片结束后不能领取剩余工作；现按完成情况补充任务，最多 8 个进程、16 个待完成任务，共享全项目 GEE 槽位。原生批次身份、覆盖日历及全部文件校验保留。初始化沿用同一合法凭据，父进程完成刷新后只在内存中供子进程复用，未进行新授权。
D6 曾因代理连接重置中断；已补齐 SDK 初始化及旧原生 GET 路径的共享限流、逐请求遥测和有限随机退避，减少空 TCP 探测，并把受影响的 D6 进程从 4 降为 2。首次三次整体续跑已用尽，检查错误并部署传输修复后仅额外允许一次整体续跑。当前状态单列在队列中；未完成块不计入完成量，也不冒充自然缺测。代理连接重置的底层原因尚未完全确定。
Google 与选定下载仍依赖已验证 SSH 反向代理；期间一次隧道中断已恢复并保留失败日志。CPU 槽位依据全机负载回退，不抢占其他项目。全国处理尚未完成，数据仍为 FINAL_DATASET_PARTIAL，不开展科学实验。

<!-- TIMEOUT_RECOVERY_UPDATE -->
# Stage 1C 读取超时修复与恢复

快照 UTC：2026-12-07T06:47:47.826286+00:00。

生态 828/828 期；火灾 242/242 月；2014 GPP 修复聚合 46/46 期。**尚未完成最终验收或冻结。**

已定位并处理：签名刷新持有缓存锁等待全局下载槽位、下载错误持有槽位等待签名刷新的互相等待风险；GDAL 重试成功后遗留错误状态；部分大 Range 在直连路由持续超时。签名刷新现在不占用数据下载槽，保留独立元数据容量，缓存使用单次共享刷新。

真实生产证据：约 1.5–3 MB 数据块在直连中超过 40 秒，经既有服务器反向代理后约 0.6–1.5 秒完成。后续请求已优先走该代理，并保留有界重试及直连回退；不是重新下载已验证块。

恢复前完整复核：{'modis': 10226, 'fire': 9918, 'gpp_repair': 3266}，共 23,410 个已验证块。科学函数 AST 与保留版本一致；原生比例、QA、面积交叠及历史身份未改变。

火灾新增按源瓦片共享 COG 读取，只提交未验证窗口，调用原有 one_burn 统计函数并保留原检查点身份。切换时 psutil 的 pidfd 等待接口出现 EINVAL；确认旧写入进程退出后重启，已发布月分区与验证块保留。辅助等待程序已改为有界状态轮询。

控制器修复：不再仅因磁盘 busy_time 超过 95% 降低网络并发；同时要求实际平均 I/O 等待达到 25 ms 或主机 iowait 达到 5%。实测诊断见 stage1c_io_pressure_diagnosis.json。请求失败、429、内存及磁盘空间压力仍触发退避。三项判定回归测试通过。

生态执行适配器在已发布日期检查点切换为最多 16 个瓦片进程，并受 CPU 配置及既有全局 PC 请求限额约束，减少日期末端瓦片排队；原科学驱动及稳定归并顺序未改。07:55–07:59 UTC 的 24→30 RPS 短试受旧磁盘判定和并发变化干扰，已回退，不作为加速证据。

| 生产窗口 | 分钟 | 成功/请求 | 生态新期数 | 火灾新月数 | GPP 修复新期数 | 共同支持合格记录/小时 |
|---|---:|---:|---:|---:|---:|---:|
| 恢复后直连优先 | 9.79 | 1101/1226 | 0 | 1 | 0 | 0.0 |
| 代理优先 | 1441.16 | 650760/654333 | 752 | 185 | 28 | 507551.7 |

窗口涉及不同未完成分区及变化中的并发，不能把两段速率比声称为受控因果加速比。完整数值保存在同名 performance JSON。当前 GEE 下载已完成，本次不新增认证或源产品；未获得新的 EECU 自动读数。

合格记录速率按实际发布文件中的历史森林身份合格标记与原有 >=50% 有效森林面积标记计算；EVI、GPP 和共同支持分别计数。它不同于处理完成记录数，不把 QA 不足记录算作有效观测。

最终验收程序先检查完整日历，再逐网格、类型、年份审计主键、面积、原生 QA、缺测及辅助覆盖；核验来源与处理载荷 SHA-256，冻结代码/配置/字典及清单，最后原子写入 READY 版本。缺少任何必要条件均不得冻结。
