# 增量修复与验证

| ID | 修改 | 证据 |
|---|---|---|
| F1 | 生长季有效/预期天数作分母，另存全窗与原始观测覆盖；未知生长季不当休眠；单次截断与固定复合损失并存 | test_round2a：6生长槽全有效时 growth=1，full=0.5；旧覆盖0.5会被75%门槛拒绝，新指标保留有效结果 |
| F2 | metric_parameters 统一观测/预测/情景的最低基准、恢复比例、连续槽数、峰值滞后、下一事件；恢复差可负、删失不填0 | ecology/evaluation/windows/pipeline；回归测试 |
| F3 | 保留原始面积、QA、地图来源；stable_retrospective 不伪造 map_year；动态未来地图拒绝 | round2a_data 与真实 eco_series |
| F4 | 真实 CVP 候选筛选，原始各年类别多边形交集；ERA5 原生坐标+0.5中心交叉验证 | candidate_grid_audit/native_grid_validation |
| F5 | 有界原生窗口、独立 EVI/NDVI QA、DOY、真实下载与哈希；并发≤2、最多一次重试、错误即停、UNKNOWN闸门；缓存不重复下载 | round2a_gee；5项真实文件及缓存回放 |
| F6 | 实际 processed_dir 解析与配置哈希；参考期土壤水分不因未用气象缺失而丢弃；单位/QC独立 | config/data/round2a_data |
| F7 | 独立阶段 runner/observe 不进入 fit/retrieve/scenario；模型依赖 lazy；旧 CLI --resume 尊重实参；回顾队列拒绝前瞻窗口 | scripts/run_round2a.py 与无 torch 导入测试 |
| F8 | 40/20、73pentad、至少4槽、5 pp/pentad是继承的 E1-inspired 工作定义；保留首次最低点/闰年/ties/MPDD测试 | docs/assumptions.md；未获得完整 E1 方法与补充资料 |

合成指标差异示例：12槽各16天，6槽为生长季，EVI=0.4、基准=0.5。旧全窗覆盖=0.5，低于0.75，累计损失NA；新生长季覆盖=1，累计相对损失19.2异常×天。此为精确回归fixture，不是真实森林效应。真实 Batch 0 没有合法历史基准，因此不计算虚假的前后生态指标差。

额外发现：MODIS SR-ORG:6974 的 GEE WKT 包含6371007.181m球体参数，而本地 GeoTIFF 解码丢弃这些参数后使用WGS84椭球。使用实际原始WKT重建坐标解释，3个原生像元中心与云端坐标误差均为0（返回精度）。原始TIF未改写。CVP的Krasovsky datum缺少严格现代基准转换参数，保留这一定位局限。

未进行大模型训练、结构创新、反事实模拟或全国下载。观测/历史统计代码已编写；其真实长时序执行状态见独立实验状态表，不能因单元测试通过称为科学验收完成。
