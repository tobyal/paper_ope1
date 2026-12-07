# Stage 1C 服务器迁移报告

生成时间（UTC）：2026-12-05T20:05:38.209502+00:00

**迁移状态：SERVER_PRIMARY_ACTIVE。Stage 1C 正式建设已转移到服务器。全国数据集仍在建设，尚未通过最终验收或冻结为 READY。**

## 1. 服务器资源

- 操作系统：Linux-5.15.0-119-generic-x86_64-with-glibc2.35。
- CPU：72 个物理核、144 个逻辑线程；Xeon Platinum 8352V 双路。
- 内存：503.470 GiB；审计时可用 437.760 GiB。
- GPU：4 张 NVIDIA RTX A6000，每张约 48 GiB；本阶段不训练模型、不占用 GPU。
- 研究磁盘：审计时可用 441.922 GiB。继续执行总预算 250 GiB、至少保留 40 GiB；预算同时计入本地保留副本。
- 服务器还有其他项目运行任务；未停止或修改这些任务。全国森林面积阶段使用 8 个 CPU 工作进程。

## 2. 实际运行路径及代码

- 当前项目：`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1`。
- Python：`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/.venv_stage1c_py312/bin/python`；3.12.16 (main, Dec  1 2026, 15:53:36) [Clang 23.1.3 ]。
- Git：git version 2.34.1；GitHub 基线 `fa59adec9c1e713604dedef53c75d2c198946257`，工作分支 `stage1c-server`。
- 远程仓库：<https://github.com/tobyal/paper_ope1>。已拉取最新 main 并同步本地代码；本次未向 GitHub 上传数据或认证信息。
- 旧目录 `/mnt/sda/ubuntu/lkx/papers/paper_ope1` 含未提交 Round 2A 修改，保持原状。
- 独立 Python 3.12 环境沿用 Stage 1B 锁定的 NumPy/Pandas/PyArrow/Rasterio/PyProj/Shapely/SciPy/GEE 等核心依赖版本。
- Windows Python、7-Zip 和磁盘路径改由 `configs/server_runtime.yaml` 覆盖，7-Zip 使用 `/usr/bin/7z`。
- 历史路径通过 `configs/server_path_map.json` 的明确前缀映射解析，拒绝目录穿越及未登记的 Windows 路径。历史 manifest、sidecar 和科学处理 ID 不被重写。

## 3. GEE 实际验证

- 项目：`myproject-516718`；用户通过 Google 官方远程流程完成授权。
- 已实际验证 ERA5-Land 1981 年及 MCD12Q1 2003 年集合、原生网格、历史值及下载到服务器的 GeoTIFF。
- 认证文件仅保存在用户专用 GEE 目录，权限 0600；令牌不进入 Git、日志或普通配置。
- 原授权文件的显式 scope 列表导致 `invalid_scope`；客户端改为刷新用户已授予的 scope，没有请求额外权限、复制本机令牌或修改令牌内容。
- 当前授权不能列出项目 operations（`ACCESS_TOKEN_SCOPE_INSUFFICIENT`）；同步真实栅格下载已验证通过。现有任务数量因此记为 UNKNOWN，没有取消任务。
- GEE 每个原生气象请求最多 896 波段、解压响应小于 32 MiB。用户随后明确确认本月已用 3.33%、剩余 96.67%，授权共享自适应并发（初始 16，最大 32）和有限重试。D2、D4 修复、D6 使用同一全局限流器；监控接口 403 不阻塞正常下载。该人工读数带时间保存，不冒充实时 EECU 计量。
- Google Cloud Console 后续链接统一添加 `authuser=1`；使用服务器已有凭据，真实初始化、读取与下载通过后不重新认证。

| 数据 | 实际下载字节 | 状态 |
|---|---:|---|
| D2 | 4066 | PASS；原生几何校验通过 |
| D6 | 869 | PASS；原生几何校验通过 |

## 4. 数据平台访问

| 平台 | 服务器直连 | 经已验证 SSH 转发 |
|---|---|---|
| STAC | PASS / 200 | PASS / 200 |
| COG_Range | PASS / 206 | PASS / 206 |
| Zenodo | PASS / 200 | PASS / 200 |
| Figshare | 失败 / 403 | PASS / 200 |
| Google_Drive | 失败 / ConnectionError | PASS / 200 |
| Hansen | PASS / 206 | PASS / 206 |
| SRTM | PASS / 206 | PASS / 206 |
| GEE_network | 失败 / ConnectionError | PASS / 200 |

COG、Hansen、SRTM 均检查了真实 HTTP 206 数据体；Google Drive 年度 TIFF 也返回 206 和有效 TIFF 文件头。
服务器 `127.0.0.1:17892` 是已检查、实测可用的 SSH 反向转发端口，并非把 Windows `17891` 原样当作服务器代理。Google/GEE/Figshare 仍依赖本机代理及该隧道在线。后续真实 512 KiB Range 比较中，COG 和 SRTM 两条路线哈希一致，经转发更快，因此这些下载已显式选用转发；STAC、Zenodo、Hansen 继续使用已验证直连。详见 `stage1c_network_route_benchmark.json`。

## 5. 同步与完整性

- 基础清单：1,713 个文件，10,714,993,661 字节（9.979 GiB），全部 SHA-256 相符。
- 补充早期 ERA5：2 个文件，4,575,776 字节，双端 SHA-256 相符。
- 废弃 D1 目录未上传：3,640 个文件、22.284 GiB（包含 31 个旧年度压缩包及已存在的展开文件）；全部继续保留在本地。
- 未删除任何本地数据。已完成的数据保留；迁移期间本地没有全国获取进程。

| 数据组 | 文件数 | 同步大小 |
|---|---:|---:|
| data/processed/stage1b | 359 | 0.719 GiB |
| data/raw/era5_land | 3 | 0.000 GiB |
| data/raw/forest_age | 3 | 1.858 GiB |
| data/raw/forest_age_candidate_v4 | 5 | 3.341 GiB |
| data/raw/forest_type_cvp | 15 | 0.007 GiB |
| data/raw/hansen | 12 | 0.160 GiB |
| data/raw/modis_burned_area | 16 | 0.000 GiB |
| data/raw/modis_evi | 48 | 0.001 GiB |
| data/raw/modis_gpp | 16 | 0.000 GiB |
| data/raw/modis_landcover | 12 | 0.000 GiB |
| data/raw/representative_samples | 120 | 0.001 GiB |
| data/raw/srtm | 18 | 0.098 GiB |
| data/raw/tropomi_sif | 9 | 3.491 GiB |

来源记录、空间索引、处理数据库、历史修订及报告一并同步。基础清单核验之后的路径兼容修复及 Stage 1C 新代码单独登记 SHA-256。

## 6. 检查点恢复与测试

- 5,728 个 VERIFIED 检查点，266 个输出分区，SQLite 完整性检查通过。
- D2、D3、D4、PAIR、D6、D8 均执行 cached 恢复检查，识别为可复用结果，未重新获取这些检查点的原始数据。
- 所有历史处理 ID、payload SHA-256、数据库文件和三份 provenance/manifest/index 文件 SHA-256 保持一致。
- 历史失败及被替代记录保留，不能把这些历史记录当作当前数据缺失。
- 自动化测试：41 项通过，0 项失败；包含原 Stage 1B 验收及新增路径隔离、跨瓦片充分统计量、闰年/缺测五天序列测试。

- 后续完整测试：50 项通过，0 项失败；包含共享跨进程并发、异常释放、原生修复日历去重和逻辑数据接口。性能、故障和当前并发见 `stage1c_performance_optimization.md`。

## 7. Stage 1C 接续进展与未完成事项

- 全国 63,131 个候选网格 × 7 期 CVP 地图真实面积交叠全部完成。按 30%/10%/5 km² 预定规则冻结 31,837 个获取网格，并已审计 20%/30%/50% 阈值。
- 与 Stage 1B 350 条原有面积记录对比，最大绝对差小于 0.000016 m²。研究获取范围使用历史并集；年度森林身份仍严格使用观测年之前的地图。
- 全国 1981–2020 日尺度气象和五天序列任务已在服务器启动。目标 465,138,570 条日网格记录；尚未完成的时间步不会标记为自然缺测。
- 真实跨 MODIS 瓦片共同支持、D8 归并及全国原生面积守恒门槛已通过；SIF 三年度 123 期、3,915,951 条网格记录已完成，源时间支持限制保留。
- D5 V4 官方许可仍为空，已作出 NOT_ADOPTED 决定；V2/V4 代表性原文件保留。
- 2014 GPP 已完成 20 个真实窗口跨渠道对照及 NASA 原 HDF 访问调查。2013/2015 的 10 个对照窗口严格 QA 有效掩码及有效值一致，2014 窗口存在实际分发差异；同版本 GEE 全年 46 期修复准备已记录，尚未应用全国替换。
- 尚未完成的是全国气象、生态、年度及扰动数据处理、GPP 来源修复实施和最终质量验收；基础文件迁移与 GEE 实际历史下载验证已完成。当前处理数量见 `stage1c_live_status.json`。
- 对 Windows 绝对路径的历史记录采用安全解析，不重写来源身份；旧 Stage 1A 的 Windows 环境审计等历史脚本保留为档案，不作为服务器运行入口。
- 网络独立性仍有限：Google 平台使用本机代理的 SSH 转发。若隧道中断，受影响请求有限重试后保留检查点；不冒充数据缺测。

## 8. 最终数据保存位置

`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1/data/processed/final_research_dataset_v1`

冻结元数据目标：`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1/data/metadata/final_dataset_v1`。

当前状态为 FINAL_DATASET_PARTIAL，尚未进行最终数据集版本冻结；科学实验和模型训练未开始。

证据：`data/metadata/server_migration/`，`reports/server_migration_tests.xml`，`logs/server_migration_tests.log`，以及各 Stage 1C 任务日志。
