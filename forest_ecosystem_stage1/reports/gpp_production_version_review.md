# GPP 重复生产批次审查

2014 年相同日期/瓦片出现多个 MOD17A2HGF Collection 6.1 生产记录。正式聚合拒绝重复条目，没有将重复记录求和、平均或按观测值选取。

选择规则：固定 Terra、产品、Collection 061、获取日期、瓦片和原生几何，只选文件名生产 UTC 最新的条目。原始全目录保留，选择目录另存；应用时需要对应 region/year 锁。此规则是本项目的可复现选择策略，不宣称发布方逐条标记了旧条目撤回。命名依据：[NASA MODIS 文件命名说明](https://landweb.modaps.eosdis.nasa.gov/help/hdf_filename)。

两个区域各选 2014-01-01 和 2014-07-12，比对最早与最新生产批次的真实原生 GPP/QC 窗口。四个对照中原始 GPP、QC 和有效掩膜均逐像元相同；这仅说明这些窗口一致，不外推全部文件相同，也没有根据这些数值决定选择。16 个异常案例原始资产永久保留。

原始目录中一个不与东北试验窗口相交的瓦片，其 STAC created 比文件名生产时间晚一秒；保留二者，并以有文档依据的文件名为生产标识，原因不推断。几何、日期、Collection 和平台均一致才允许选择。

精确候选/选定 ID、实际对照、当前是否应用及时间见 gpp_production_version_review.json。补算成功与否以 continuous_research_data_coverage.csv 和 processing_failure_resolution.csv 为准。
