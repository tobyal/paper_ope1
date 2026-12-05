# Stage 1 真实数据获取报告

更新：2026-12-05 19:18:15 Asia/Shanghai。本报告由现有文件及验证记录生成；进行中的下载将在下一次运行报告入口时更新。

当前仅进行数据获取与可行性检查。未开展训练、预测、干旱事件识别、生态结论分析或最终 0.1° 重采样。旧项目及此前约 31.75 GiB 数据保持不变。

## 当前结果

|数据|状态|已验证文件|已保存 GiB|
|---|---|---:|---:|
|D1 Annual planted/natural forest maps|PARTIAL_DOWNLOADED|31|21.564|
|D2 ERA5-Land daily|SAMPLE_VERIFIED|1|0.000|
|D3 MODIS surface reflectance|SAMPLE_VERIFIED|24|0.000|
|D4 MODIS GPP|SAMPLE_VERIFIED|8|0.000|
|D5 CAFA V2.0 annual forest age|SAMPLE_VERIFIED|1|1.858|
|D6 MODIS land cover|SAMPLE_VERIFIED|4|0.000|
|D7 SRTM GL1|SAMPLE_VERIFIED|1|0.018|
|D8 MODIS burned area|SAMPLE_VERIFIED|8|0.000|
|D9 Hansen Global Forest Change|SAMPLE_VERIFIED|2|0.117|
|D10 TROPOMI ANN dcSIF|COMPLETE_VERIFIED|3|3.491|

已保存且有校验记录的源文件/原生窗口共 83 个，合计 **27.047 GiB**；原始数据目录当前文件占用约 **27.768 GiB**，后者另含已解压副本、元数据侧车和未完成的 `.part` 文件。COG HTTP Range 网络传输量大于小窗口文件体积，未伪称已测量全部网络流量。完整文件明细见 `data/metadata/file_inventory.csv`。

## 已有资源与隔离

新项目：`E:\codex_projects\paper_ope1\forest_ecosystem_stage1`。原始文件实际位于 `F:\codex_data\forest_ecosystem_stage1\data\raw`，由项目内 `data/raw` 目录链接访问。
复用原 Python 3.12 环境、GEE 本地凭据和 `myproject-516718` 项目；凭据不复制、不写入日志。
旧 ERA5 1981 季度文件已按 SHA-256、变量和原生仿射核验，作为只读外部引用登记在 `D2_reusable_external_files.json`。由于旧 TIFF 未写逐波段名称，又按原导出清单核对两个季度首末日的 7 个变量，共 28 个原生源值与 GEE 完全一致（`external_era5_source_crosscheck.json`）。旧文件不复制、不修改，体积不计入本轮下载；数据状态表单独列出复用样本年份。旧 CVP 七期图和 MOD13Q1 与本次 D1/D3 产品不同，不替换新数据；既有重采样或 NDVI 结果不作为本阶段原始数据。详见 `existing_reusable_assets.csv`。

## 数据源、版本及时间覆盖

- D1：[Zenodo v2](https://zenodo.org/records/15559086) 的 31 个年度 `.7z` 清单总量精确为 23,153,996,256 字节，当前已校验 **31/31** 个年度。2020 首先下载并通过发布方 MD5、7-Zip 全成员 CRC 检验，解压为 3,516 个原生 GeoTIFF。实测试验瓦片仅发现 10、11、12，NoData=-128；用户确认类别对应尚未验证。`D1_class_mapping.yaml` 保持三个映射为 null，禁止生成 PF/NF 掩膜。原始文件集合完成与类别语义通过分别登记；分类未验证时数据集仍为 PARTIAL_DOWNLOADED。其他年度以各自文件校验记录为准，未完成文件不计入已验证数。
- D2：ERA5-Land 7 个指定变量已获取 **2003-07-01—2003-07-07** 原生 0.1° 小窗口，保留 K、m、J/m²、m³/m³ 原始单位；未执行单位转换、月聚合或水文建模。已生成 1981—2020 年按月与原生空间块的计划。
- D3：MOD09A1.061 仅下载红、近红外、蓝、反射率 QC、状态 QC、观测日序 6 个资产，四个指定年份各一个 8 日合成窗口。原始整数与质量位保持逐值一致；未计算 EVI。
- D4：Planetary Computer 中 **2003、2010、2018、2020** 的 Terra MOD17A2HGF.061 真实历史资产均可访问，已获得 Gpp_500m 和 Psn_QC_500m 共 8 个原生窗口，未用其他 GPP 产品替代。GPP 是产品的 8 日累计量，原始整数保留；STAC 的比例因子 0.0001 与 kg C/m² 单位单独登记。该产品包含输入缺失填补处理，不声称它是直接观测的无模型 GPP。
- D5：CAFA V2.0 锁定 [Figshare 记录版本 3](https://api.figshare.com/v2/articles/24464170/versions/3)，2019 文件 1,994,703,008 字节，发布方 MD5 已验证。实测原生 Albers、30 m、int16、NoData=32767；作者定义非森林=-1、扰动当年林龄=0。不能把 2019 栅格当作其他年份。当前通用 DOI 返回 V4.0；历史 V2.0 说明链接的作者 Drive 也已经是 V4 文件，未自动替换。
- D6：MCD12Q1.061 的 LC_Type1/QC 四个指定年份原生 500 m 窗口已取得。LC_Type1 使用 IGBP，QC 为类别标志，不能套用其他 MODIS 产品的位编码。GEE 导出为无损 uint16，填充值显式设为 65535。
- D7：匿名 S3 清单及 N28E118 原生 SRTM 瓦片已下载。候选清单是中国检索包络，包含边界外部分，不能直接当作最终中国森林瓦片集合；未下载全球 SRTM。
- D8：MCD64A1.061 是 Terra/Aqua 合成产品；已修正单平台筛选导致的空查询。四个历史年份 Burn_Date/QA 原生窗口已取得。Burn_Date 原始 0、日序和特殊填充值保持不变。
- D9：[GFC-2025-v1.13 官方页](https://storage.googleapis.com/earthenginepartners-hansen/GFC-2025-v1.13/download.html) 的 lossyear/datamask 清单和 30N_110E 两个完整原生瓦片已取得，服务器 `x-goog-hash` 中的 MD5 已实测匹配；0—25 的原始损失年值不截断，后续才按研究截止年筛选。datamask 0=无数据、1=陆地、2=持久水体，以官方说明为准。SRTM 响应未给出可用发布方校验和，未把其 multipart ETag 当作 MD5。
- D10：[指定 Zenodo 记录](https://zenodo.org/records/22766916) 的三个文件总量 3,747,995,054 字节，下载与完成状态见上表。2018 文件实测只有 31 个时间步，2018-05-01—2018-12-27 的区间起始日期，不能称为全年。sif_dc 的原始 int16、比例因子约 0.0001、填充值 -32768，n 计数及云量字段均保留，单位见每个 NetCDF 验证侧车。

## 原生空间与质量校验

空间审计发现 D1 发布瓦片南界接近北纬 3°，已将全量规划检索包络从 `[73,18,135.5,54]` 扩展为 `[73.0, 2.5, 136.0, 54.5]`，纳入南部瓦片。该保守包络包含境外和海域，只用于候选发现与上界估算，不等于行政边界或森林掩膜。修订证据见 `region_planning_revision.json`；pilot 原始文件未改动。

![实际源瓦片与pilot范围](pilot_spatial_coverage.png)

全部下载保留产品原生分辨率。PC COG 窗口仅做整数像元裁切，写出后逐值比对，含 QC 位；源仿射与 STAC 原生仿射、6371007.181 m MODIS 球半径均核验。GEE 与在线源的 29 个原生像元—日期—变量值通过单次批量请求核对一致，详见 `gee_native_value_crosscheck.json`。GEE 导出 MODIS TIFF 的 CRS 解码存在已知球体解释差异，因此保留在线原生投影及经过验证的 affine，后续不能仅凭 GDAL WKT 默认解释重投影。

`native_sample_quality.csv` 给出 PC 样本的缺失、原始数值范围、QC 原始分布与观测日序检查；`gee_native_sample_quality.csv` 逐波段检查 ERA5-Land 和土地覆盖的缺失、非有限值及未定义类别。未降低 QA 阈值填补数据，未对不同产品进行拼接。下载的 SHA-256、MD5（发布方提供时）、文件大小、CRS、比例因子、offset、nodata、变量名及实际时间均保存于文件侧车和清单。权威类别说明保存在 `categorical_definitions.yaml`，D1 映射仍为空。

`sif_native_coverage.csv` 逐时间步登记中国检索包络内 SIF、云量和观测数的有效值数量，保留负 SIF；它是数据覆盖检查，不是森林样本统计或生态结论。`data_availability.csv` 区分发布方指定年度文件集合是否齐全与完整日历覆盖：三个 SIF 文件全部校验通过仍不补足 2018 年 1—4 月。

## 缺失、认证、错误与恢复

GEE 认证当前可用；NASA Earthdata/LAADS 环境凭据和 netrc 未发现。因为 GPP 主源可用，未使用 NASA 备用源，也不需要用户提供密码、Token 或 OAuth 密钥。

D1 仍需作者权威类别图例；用户已确认 CLASS_MAPPING_PENDING。D5 仍需作者提供 2003—2020 年的 V2.0 归档（除已取得 2019 外），当前 Drive V4 不能替代。D2/D3/D4/D6/D8 的样本不代表全部时空范围；所有缺年与范围限制列于 `data_availability.csv`。

一次 PC 签名服务 HTTP 429 已记录，并通过有限退避、容器 SAS 仅内存缓存以及已验证文件跳过恢复。重启下载器后使用现有 `.part` 的 Range 断点；若服务器忽略 Range、ETag 改变、大小或校验和不符，则保留现场并停止该文件，不静默覆盖。初始 D8 单平台空查询和 CAFA 当前版本差异均已保留审计证据。

Hansen 候选资产中的 `lossyear_20N_130E` 返回 HTTP 404；完整响应状态和文件大小见 `D9_tile_manifest.csv`。候选瓦片尚未通过最终中国空间筛选，不能将缺失文件自动填零或认定没有森林损失。当前已取得的 30N_110E 两层文件不受此问题影响。

旧 ERA5 源值复核的首个请求因 `maxPixels=4` 小于 7 波段计数而失败；将该单点检查上限设为 64 后，同四个日期—点位的批量核验成功，未扩大空间范围。失败与重试日志均保留。GEE 实际 EECU 未从计费接口取得，记录为 UNKNOWN，不以下载文件大小冒充计算消耗。

## 下一阶段就绪判断

**D1—D4 尚不足以开始全国尺度数据处理或生态研究。** D2/D3/D4 的原生读取、质量字段和历史可访问性已经可行；D1 数字标签尚不能解释为 PF/NF，且全国完整历史气象、反射率和 GPP 尚未取得。可继续文件校验、目录规划和下载器维护；本轮不执行最终重采样、事件建模或科学分析。

## 复现与测试

入口：`scripts/data_acquisition/download_all.py --mode pilot`；实际本轮已逐数据源运行同一下载模块。全量 D1/D10 使用 `--mode full --datasets D1 D10`；其他全量文件需先形成经过空间筛选和文件大小审核的清单，再使用 `--manifest`、`--manifest-sha256` 与存储预算参数，防止将全球资产直接纳入下载。
当前测试结果见 `test_report.md` 和 `tests.xml`。断点、校验失败不发布、已有文件保护、签名 URL 脱敏、原生像元裁切、真实历史 GPP 文件和 CAFA 版本约束均有检查。日志位于 `logs/data_acquisition.log`。更新本报告：运行 `scripts/data_acquisition/report.py`。
完整性复核入口：`scripts/data_acquisition/validate_project.py`；D1 全部年度完成后加 `--require-annual-archives`。输出 `data_quality_report.md` 和 `project_validation.json`，重新计算文件 SHA-256 与发布方校验和。
