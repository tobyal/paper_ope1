# Stage 1B Revised 操作与语义

本轮规范为 stage1b_revised_task.md，覆盖旧 Stage 1B 中冲突的原始影像长期保存策略。已经验证的原始文件、历史报告和旧 D1 均保留。

## 实际目录

- 项目：E:/codex_projects/paper_ope1/forest_ecosystem_stage1
- 原始目录 junction：data/raw → F:/codex_data/forest_ecosystem_stage1/data/raw
- 研究数据：data/processed/stage1b
- 完整科学版本指纹：data/metadata/processing_scientific_revision.json
- 进度/最终验收：reports/stage1b_revised_report.md

## 恢复入口

在上述项目目录和现有 .venv_round2a Python 下运行：

```powershell
python scripts/data_acquisition/build_research_dataset.py --mode era5
python scripts/data_acquisition/run_modis_partition.py --region southeast --start 2003 --end 2020
python scripts/data_acquisition/run_modis_partition.py --region northeast --start 2003 --end 2020
python scripts/data_acquisition/acquire_pilot_auxiliary.py --mode landcover
python scripts/data_acquisition/acquire_pilot_auxiliary.py --mode burned
python scripts/data_acquisition/acquire_pilot_auxiliary.py --mode static
python scripts/data_acquisition/coverage_validation.py
python scripts/data_acquisition/audit_pilot_auxiliary.py
python scripts/data_acquisition/audit_native_quality.py
python scripts/data_acquisition/audit_processing_failures.py
python scripts/data_acquisition/report_stage1b_revised.py
python scripts/data_acquisition/report_resource_scenarios.py
```

运行前检查实际进程与锁。不得对同一 region-year 同时提交重复执行器。不同已明确分配的 region-year 分片可并行，SQLite 事务与分区导出锁防止元数据和最终文件写入竞争。每个源 Item 最多四个资产读取线程，GEE 同步提取单请求推进；不创建全国导出队列。

已完成任务按源版本/Item、原生窗口、研究网格、CVP 哈希/年份、QA 配置、聚合代码和检查点哈希判定；不是按文件存在判定。科学代码改变会阻止无审查沿用旧指纹。若需新科学版本，应保留旧结果，建立独立版本，重新进行真实数据对照。

生产批次重复需先审查。2014 GPP 的候选及选择规则保存在 gpp_production_version_review.json；固定 Collection 061，只按生产 UTC 选择最新的同日期/同瓦片条目，不按观测值筛选。原始完整目录保留在 stac_catalog_history，受审查目录在 reviewed_catalog。应用前必须取得对应 region/year 锁。若已有 EVI 网格结果但缺少共同支持配对，可能必须重读原始 EVI 像元；无法从网格均值还原像元交集。额外流量单独记录于 paired_replay_transfers。

配对检查点另外绑定两项实际输入的 processing_id、payload SHA 和源 Item/窗口。恢复时核对当前目录中的源批次和原生仿射；任一输入变化都不能直接沿用旧配对。该恢复元数据升级保留原数值 payload，审计记录在 paired_checkpoint_identity_upgrade.json。短暂输出发布失败不再覆盖已验证 payload，失败尝试单独记录。

实际环境版本在 stage1b_runtime_versions.json 和 requirements-stage1b.txt。绘图使用已安装 Matplotlib 的 D:/ProgramData/anaconda3/python.exe，版本在 stage1b_plot_runtime_versions.json 和 requirements-stage1b-plots.txt；没有在运行中的获取环境安装或升级依赖。plot_pilot_quality.py 只生成数据质量图。

## 物理/生态语义

ERA5 使用原生网格中心，气象每格每日一条，人工林和天然林共享；不是分别观测的根区水分。D2 1981–2020 的 14610 天和七变量保持完整目标。

森林面积是 CVP 分类多边形、ERA5 格网和 MODIS 像元的地理交叠。CVP 只有 1 km、五年一期身份，NoData 是未知。历史年份严格选用之前最近一期地图；2020 年观测参考 2015 年地图。获取规划的历史并集不替代正式时点身份。

EVI 在通过官方产品 QA 的原生像元上先计算，再进行面积加权。GPP 比例因子只应用一次，单位 kg C/m²/合成周期；源产品含模型及填补输入。MOD17 GPP 年末累计周期为 5/6 天。MOD09A1 的原生八日窗口可以跨年；本次保留的真实像元日序证实了次年 1–3 日观测，不能套用 GPP 年末截断规则。部分源 XML/STAC 结束日期比实际像元日期早一天，原标注完整保留，不推断原因。EVI 日序统计以起始年为基准展开，并保存 ISO 最早/最晚观测日期。EVI/GPP 配对排除超出 GPP 周期的 EVI 观测，不插值。没有干旱识别、恢复分析、性能结果或模型训练。

v2→v3 的逐任务迁移记录在 reports/temporal_revision_migration.json；旧 SQLite、清单和原 payload 完整保留。不受影响的数据经过所有已有科学列精确相等核验，日期边界有变化的 EVI 从源原生窗口重算。复用未变结果不是直接把旧 QA 标签改名后接受未经验证的数据。

2003—2020 的 EVI 时间范围按合成期起始年定义，因此最后一个 2020 合成期可能包含 2021 年初的原生观测。气象仍严格保留 1981—2020 原定范围，没有补造 2021 气象。后续气象响应分析必须显式处理这一边界，本轮仅在 EVI/GPP 配对中限制到 GPP 实际周期。

## 存储、网络和临时清理

代表原始数据永久保留；常规新 COG 数据在内存读取。HTTP 计量是源数据响应体，并非网卡所有流量。研究分区和 SQLite 检查点均计入永久占用；原子输出 .part 与事务日志属于短暂额外空间。

已有任何原始数据不删除。cache_safety.py 仅允许 data/cache/stac_windows 内、带本轮 ownership 标记、可重新获取且输出哈希验证完成的单个临时文件。当前没有以清理方式释放旧数据空间。80 GiB pilot 上限不变。

## 验收

全国扩展仍有明确边界：当前两区各只有一个实际相交 MODIS 瓦片。核心 EVI/GPP 可合并瓦片面积矩，但跨瓦片共同支持配对和 D8 分区归并尚未经过全国边界案例验证。现有 pilot 验收不能替代这些检查；全国方案必须先补充边界案例、去重调度和明确的资源预算，本轮不启动全国读取。

源发现、读取、聚合、有有效面积、面积达到 50% 阈值分别统计。50% 只用于报告，不删低质量行。日期完整不表示每期都有无云观测；缺测不填零、不插值。STAGE_1B_REVISED_PASS 必须依据完整试验日历、正确空间支持、QA 与来源验证，不能仅凭下载器或数个日期。
