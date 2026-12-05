# Stage 1B — Dataset Migration and Continuous Data Acquisition

# 1. 项目背景

项目根目录：

E:\codex_projects\paper_ope1

当前工作目录：

E:\codex_projects\paper_ope1\forest_ecosystem_stage1

GitHub：

https://github.com/tobyal/paper_ope1/tree/main/forest_ecosystem_stage1

目标期刊：

Forest Ecosystems

母论文：

Understanding flash drought variations in China's planted
and natural forests through machine learning counterfactual analysis

DOI: 10.1016/j.fecs.2026.100462

当前研究目标：

研究历史干旱经历与人工林、天然林干旱后生态功能恢复
之间的关系，重点研究土壤水分恢复、冠层绿度恢复和
生产力恢复之间的差异及历史依赖性。

当前阶段仅进行数据建设，不开展正式科学实验。


# 2. 当前项目状态

Stage 1A 已经完成。

根据上一阶段 GitHub 报告：

- 已验证83个源文件或原生数据窗口。
- 已验证数据总量约27.047 GiB。
- 自动化测试12项通过。
- GEE授权已经可用。
- Planetary Computer历史MODIS数据已经成功获取。
- D1旧数据31个年度压缩包已经全部下载。
- D10的2018—2020年SIF文件已经全部下载。
- D2—D9大部分数据仍处于样本验证阶段。
- D5仅获得2019年CAFA V2.0数据。

原始数据实际存储位置：

F:\codex_data\forest_ecosystem_stage1\data\raw

现有项目中的data/raw是目录链接。

优先复用：

- 当前Python环境
- 已有GEE授权
- HTTP代理配置
- 已有下载脚本
- 已有数据文件
- 已有验证记录

首先检查本地实际状态。

不要假设GitHub报告之后没有新增数据。


# 3. 本轮任务目标

本轮包含五个主要任务：

Task A：正式替换D1。
Task B：解决D5的版本及可获取性问题。
Task C：修复和扩展现有数据获取框架。
Task D：建立基于真实森林分布的空间下载方案。
Task E：完成典型森林区域的连续时空数据获取。

本阶段结束后，应当获得一套空间范围较小、
但具有完整长期时间覆盖的真实研究数据。

不要重复Stage 1A的零散文件下载实验。


# 4. Task A — 正式替换D1

## 4.1 停用原D1

原D1：

Monitoring planted forest expansion from 1990–2020 in China

DOI:
10.5281/zenodo.15559086

原数据已经下载31个年度压缩包，
总计约21.564 GiB。

原始类别：

10、11、12

NoData=-128

类别语义尚未获得权威确认。

项目负责人已经决定：

1. 不联系数据作者。
2. 不推测类别编码。
3. 不再使用该数据进行正式研究。
4. 不删除已经下载的数据。
5. 使用母论文采用的CVP产品替换D1。

将旧数据标记为：

dataset_id: D1_legacy
status: DEPRECATED
reason: CLASS_MAPPING_UNVERIFIED
use_for_scientific_analysis: false

旧数据及历史校验记录必须完整保留。

D1_legacy不得计入新D1的完成率。


## 4.2 新D1数据

数据名称：

1990—2020年中国人工林和天然林空间分布数据集

China Vegetation Products v1.0

Authors:
Cheng Kai, Guo Qinghua

DOI:
10.12199/nesdc.ecodb.rs.2024.025

官方来源：

https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a

本地数据位置：

E:\codex_projects\paper_ope1\dataset

预期原始文件：

China_Forest_Planted_Natural_Map_1990_2020.zip
cvp_pnfm_description_doc.zip

上述数据此前已经在旧项目Round 2A中完成过验证。


## 4.3 复用已有CVP验证依据

GitHub中的已有报告：

reports/round2a/cvp_codes.json
reports/round2a/cvp_audit.json
reports/round2a/cvp_year_manifest.csv
reports/round2a/cvp_inventory.csv
reports/round2a/cvp_class_area.csv
reports/round2a/cvp_classification_audit.md

旧项目的实际解压路径可通过上述报告定位。

已经取得的官方说明证据：

Data description.docx

分类表：

2  = Natural forest
33 = Planted forest

即：

天然林 = 2
人工林 = 33

原始说明文档SHA-256：

5fe9601d0e0408201b35020c985a88f35bdf457a9a6dda26a09ea81876a7d0f9

原始森林地图压缩包SHA-256：

9e13e6c5ccd9fefc15238b9c0cd7a77828a63c76e0ae856fa83212b08828247d

原始说明压缩包SHA-256：

cde5311183b7e8960113ac31e7eae70bd0c9393b92640ae6b1c317cde8db9cb7

请实际重新计算本地文件哈希。

重新读取原始Data description.docx。

如果本地数据与历史验证记录一致，
可以复用已有原生栅格文件。

不需要重新联网下载CVP。


## 4.4 验证七期森林地图

必须包含：

1990pnf.tif
1995pnf.tif
2000pnf.tif
2005pnf.tif
2010pnf.tif
2015pnf.tif
2020pnf.tif

预期分辨率：

1000 m

原始投影：

Krasovsky 1940 Albers

已知原始类别：

2、33

已知NoData：

-128

注意：

NoData不能直接解释为已确认的非森林。

已知空间差异：

1990—2010：
4815 × 4045

2015：
7466 × 4812

2020：
6545 × 4276

不同年份的栅格原点和空间范围不完全一致。

因此：

禁止直接按数组索引比较不同年份。
禁止直接堆叠七期原始栅格。
禁止使用双线性插值处理分类数据。

逐年验证：

- 文件完整性
- SHA-256
- CRS
- Affine
- Bounds
- Resolution
- Dimensions
- NoData
- Class values
- Planted forest area
- Natural forest area
- Valid coverage
- Source documentation
- License

必须保留原始栅格。


## 4.5 接入当前项目

新D1使用独立目录：

data/raw/forest_type_cvp/

旧D1目录保持不变：

data/raw/forest_type/

更新：

configs/dataset_registry.yaml

data/metadata/dataset_registry.yaml

data/metadata/D1_class_mapping.yaml

docs/product_semantics.md

README.md

其他所有依赖D1的代码、测试和报告。

将新D1注册为：

dataset_id: D1
product: CVP_v1_1km
doi: 10.12199/nesdc.ecodb.rs.2024.025
expected_years: [1990, 1995, 2000, 2005, 2010, 2015, 2020]
expected_files: 7
spatial_resolution_m: 1000
temporal_interval_years: 5

类别映射只有在原始说明核验通过后
才可以标记为VERIFIED。

保留旧D1的全部语义及下载历史，
不能通过覆盖元数据的方式丢失历史来源。


# 5. Task B — D5林龄数据问题

## 5.1 当前问题

D5原计划采用：

CAFA V2.0

当前只成功获得2019年数据。

其他2003—2020年度的V2.0文件
没有找到稳定的公开下载渠道。

当前官方数据目录已经更新为CAFA V4.0。

官方元数据：

https://api.figshare.com/v2/articles/24464170/versions/5

官方DOI：

10.6084/m9.figshare.24464170.v5

年度文件目录：

https://drive.google.com/drive/folders/1exF1KpGr0EJqZ10yqPIkzqLfh6gGj3Sa

上一阶段已经发现1986—2025年的
40个V4年度文件。


## 5.2 本轮执行策略

不联系数据作者。

优先验证V4.0能否替代V2.0。

执行：

1. 获取官方V4.0元数据。
2. 确认年度文件实际可访问性。
3. 获取2003—2020年文件清单。
4. 核对产品生成方法及版本变化。
5. 下载2019年V4.0代表性文件。
6. 验证原始数据格式和语义。
7. 比较2019年V2.0和V4.0的差异。
8. 核实数据许可。
9. 估算18个年度文件的下载体积。
10. 检查林龄是否利用了后续年份的扰动信息，
    记录其回溯估计性质和潜在时间泄漏风险。

保留原V2.0文件。

禁止混合V2.0与V4.0进行年度分析。

如果V4.0满足数据获取和语义要求，
将其标记为：

CANDIDATE_REPLACEMENT_VERIFIED

并提交版本切换建议。

正式切换后再统一获取2003—2020年V4.0，
本轮不擅自混用版本。

如果V4.0不可访问：

标记实际阻塞原因。

暂缓D5，不影响其他数据的获取。


# 6. Task C — 修复现有工程框架

不要重新创建一套独立项目。

在当前forest_ecosystem_stage1中
复用并扩展已有代码。


## 6.1 修复旧D1硬编码

重点检查：

scripts/data_acquisition/discover.py
scripts/data_acquisition/download_zenodo.py
scripts/data_acquisition/download_all.py
scripts/data_acquisition/audit_native.py
scripts/data_acquisition/report.py
scripts/data_acquisition/validate_project.py
scripts/data_acquisition/plot_coverage.py
tests/test_acquisition.py

当前存在针对旧D1的硬编码：

- Zenodo record 15559086
- PF_2020.7z
- 31 annual archives
- 10/11/12
- CLASS_MAPPING_PENDING
- forest_type/extracted_2020

将相关逻辑明确迁移为D1_legacy。

active D1必须使用新CVP产品。

修改后不得再次自动下载旧D1。

原有历史审计记录不得删除。


## 6.2 修复MODIS窗口缓存问题

当前download_stac.py中，
fetch_window()的缓存路径主要由以下内容组成：

source_item_id / asset.tif

这无法区分同一个源资产中的不同空间窗口。

扩展为包含以下信息的唯一标识：

- dataset_id
- product_version
- source_item_id
- asset
- native_column_offset
- native_row_offset
- window_width
- window_height

建议结构：

data/raw/{dataset}/{item_id}/{asset}/{window_id}.tif

缓存复用时必须核对：

- 原生窗口范围
- 原始仿射变换
- 产品版本
- 数据波段
- 文件哈希

对于以前的pilot窗口，
只有实际空间范围一致时才能复用。

新增回归测试：

同一MODIS资产的两个不同空间窗口，
不能错误复用同一个缓存文件。


## 6.3 修改数据完整性验证逻辑

当前validate_project.py使用固定的pilot文件数量。

例如：

D2 = 1
D3 = 24
D4 = 8

该逻辑不能用于连续数据获取阶段。

应当拆分为：

A. Integrity validation
B. Semantic validation
C. Temporal coverage validation
D. Spatial coverage validation
E. Required variable coverage validation

使用真实manifest确定预期文件集合。

禁止仅根据文件数量判断数据是否完整。

同时区分：

SAMPLE_VERIFIED
CONTINUOUS_PILOT_VERIFIED
PARTIAL_DOWNLOADED
COMPLETE_VERIFIED
AUTH_REQUIRED
NETWORK_BLOCKED
SOURCE_UNAVAILABLE
STORAGE_BLOCKED
SEMANTIC_VALIDATION_PENDING

必须明确数据完成状态对应的研究空间和时间范围。


## 6.4 扩展GEE下载执行器

当前D2已生成：

data/metadata/D2_regional_download_plan.json

但计划尚未全部执行。

扩展download_gee.py。

实现：

- 可配置原生空间块
- 可配置日期范围
- 月度或其他合理时间分块
- 下载断点恢复
- 原生网格保持
- 波段与时间索引验证
- 任务失败恢复
- 已有数据复用

注意GEE实际请求大小及任务配额限制。

不要取消其他项目正在运行的GEE任务。

下载失败后不得用插值数据替代真实气象数据。


## 6.5 扩展STAC下载执行器

扩展download_stac.py。

实现：

- 完整STAC分页
- 全时间范围检索
- 多瓦片检索
- 指定产品及平台过滤
- 原生窗口裁切
- 临时访问令牌更新
- 下载失败恢复
- 独立窗口缓存
- 波段完整性检查
- 时间覆盖率检查

保留现有的质量控制和原始数值保护机制。

对D3、D4、D8统一生成：

source_item_id
source_date
asset
tile_id
native_window
expected_output_path
download_status
verification_status

不下载无关波段。


# 7. Task D — 确定实际森林研究区域

## 7.1 空间规划原则

在新D1验证通过后，
使用CVP真实森林地图建立空间下载规划。

本轮允许进行服务于数据获取的空间计算，
但不生成正式生态学实验样本。

目标空间网格：

ERA5-Land原生0.1°网格

不要自行创建一个与ERA5-Land
存在半像元偏移的0.1°网格。

使用已经验证的ERA5-Land原生仿射变换。


## 7.2 建立森林空间候选范围

对七期CVP数据分别进行地理坐标转换。

统计每个候选0.1°网格中的：

- documented_planted_area
- documented_natural_area
- documented_forest_area
- unknown_or_nodata_area
- total_grid_area
- planted_share_of_mapped_forest
- natural_share_of_mapped_forest
- mapped_forest_fraction

明确面积统计的分母。

不能因为某个网格只有少量有效森林像元，
就将其解释为100%森林覆盖。

区分：

已确认森林面积
未明确类别面积
原始NoData区域

使用面积加权或具有误差说明的等面积聚合方法。

不使用双线性插值计算森林类别。

检查不同年份投影、范围、原点差异。


## 7.3 历史森林范围

用于下载规划的森林范围，
应覆盖相关历史时期的森林观测区域。

不能仅使用2020年森林地图，
筛选2003—2020年所有历史研究区域。

否则可能遗漏期间发生森林损失的地区。

但必须注意：

使用七期地图的并集进行下载规划，
不意味着可以使用未来森林身份定义历史样本。

最终事件级森林身份需要在后续阶段
依据事件之前的观测和独立扰动证据确定。

本轮不生成虚假的逐年森林身份标签。


## 7.4 全国下载规划

生成以下数据的候选空间窗口：

D2 ERA5-Land
D3 MODIS Surface Reflectance
D4 MODIS GPP
D6 MODIS Land Cover
D7 SRTM
D8 MODIS Burned Area
D9 Hansen Forest Change

只针对研究相关的森林区域生成下载清单。

区分：

- 全国候选瓦片
- 实际森林相交瓦片
- 实际需要读取的原生窗口

不要将中国外接矩形直接当作森林研究区域。

本轮仅生成全国下载规划及规模估算，
不直接启动全国全量下载。


# 8. Task E — 连续时空数据获取实验

## 8.1 实验目标

Stage 1A已经证明数据源可以访问。

Stage 1B需要进一步证明：

我们能够在同一批森林区域内，
获得完整、连续、相互匹配的长期观测数据。

不能继续仅下载几个年份、
几个日期的零散样本。


## 8.2 选择代表性研究区域

基于经过验证的CVP地图，
选择2—3个具有代表性的森林区域。

优先考虑：

- 东北温带森林区域
- 华北或北方森林区域
- 南方亚热带森林区域

上述是候选方向。

最终区域必须根据实际森林分布确定，
不能机械选择坐标。

选择要求：

1. 包含足够的人工林与天然林候选网格。
2. 具有不同气候背景。
3. 数据源具有合理覆盖。
4. 不根据干旱恢复结果选择区域。
5. 不根据GPP变化大小选择区域。
6. 控制整体下载规模。

建议每个区域首先选择20—50个
连续或相邻的0.1°候选森林网格。

根据实际数据和存储预算调整。

记录实际区域范围和选择依据。


## 8.3 D2 — ERA5-Land

数据源：

ECMWF/ERA5_LAND/DAILY_AGGR

时间范围：

1981-01-01至2020-12-31

保留日尺度原始数据。

需要七个变量：

temperature_2m
dewpoint_temperature_2m
total_precipitation_sum
surface_solar_radiation_downwards_sum
volumetric_soil_water_layer_1
volumetric_soil_water_layer_2
volumetric_soil_water_layer_3

预期时间覆盖：

14610个日时间步。

1981—2010用于气候基准。
1990—2020用于历史干旱分析。

本轮不计算：

VPD
土壤水分百分位数
根区水分派生值
干旱事件

保留原始单位和波段顺序。

对于旧项目的ERA5文件，
只有空间位置、日期、波段、单位、
源产品及仿射变换一致时才可复用。


## 8.4 D3 — MODIS EVI Source

产品：

Terra MOD09A1 Collection 6.1

STAC Collection：

modis-09A1-061

时间范围：

2003—2020

时间分辨率：

8天合成

需要六个资产：

sur_refl_b01
sur_refl_b02
sur_refl_b03
sur_refl_qc_500m
sur_refl_state_500m
sur_refl_day_of_year

保留原生500 m网格。

检查全部预期合成周期。

2003—2020名义上约828期。

以官方产品合成日历和实际源时间为准。

不得将年末合成周期强制当作完整8天。

本轮不计算最终EVI。


## 8.5 D4 — MODIS GPP

产品：

Terra MOD17A2HGF Collection 6.1

STAC Collection：

modis-17A2HGF-061

时间范围：

2003—2020

时间分辨率：

8天

需要资产：

Gpp_500m
Psn_QC_500m

保留原始整数值、比例因子、
单位及质量控制信息。

检查D3与D4的时间对应关系。

注意：

GPP为合成周期累计量，
并非每一天独立观测的GPP。

GPP是模型估计产品，
不是真实光合作用的直接测量。

本轮不计算：

GPP异常值
累计生产力损失
恢复时间


## 8.6 D6 — Forest Vegetation Type

产品：

MODIS/061/MCD12Q1

时间范围：

2003—2020

变量：

LC_Type1
QC

要求：

18个年度观测完整性检查。

保留原始分类编码。

不能用MCD12Q1区分人工林与天然林。


## 8.7 D7 — Terrain

产品：

SRTM GL1

获取与试验区域相交的必要瓦片。

保留原始高程数据。

不下载全球数据。

本轮不需要正式计算坡度等派生变量。

记录SRTM原生覆盖限制和空洞情况。


## 8.8 D8 — Fire Disturbance

产品：

MCD64A1 Collection 6.1

时间范围：

2000-11至2020-12

需要波段：

Burn_Date
QA

保留原始月度数据。

检查242个预期月度时间步。

不能将缺失数据解释为未发生火灾。

不能将全部Burn_Date=0
直接解释为可靠的无火灾观测。


## 8.9 D9 — Forest Loss

产品：

Hansen Global Forest Change v1.13

需要：

lossyear
datamask

只获取必要瓦片。

保留原始损失年份编码。

对于404等不可访问瓦片：

核实实际研究区域是否需要该瓦片。

如果需要，记录覆盖缺口。

禁止将缺失瓦片填充为0。


## 8.10 D10 — SIF

2018、2019、2020三个年度文件
已经全部下载完成。

不重复下载。

检查现有文件完整性。

根据本轮研究区域检查真实观测覆盖。

特别注意：

2018年从5月开始。

不能人为补全2018年1—4月数据。

保留：

SIF
观测数量
云量
时间信息
质量信息

本轮不进行SIF生态学分析。


# 9. 数据获取预算与执行策略

上一阶段全国数据估算：

D3约1378.51 GiB
D4约242.39 GiB

两者合计超过1.5 TiB。

禁止盲目执行全国MODIS原始瓦片下载。

本轮需要：

1. 先生成连续区域pilot的完整下载清单。
2. 估算实际数据体积。
3. 检查F盘当前可用空间。
4. 检查必要的临时文件空间。
5. 使用受控并发执行。
6. 保留断点续传。
7. 文件完成后立即进行完整性检查。
8. 已验证文件不重复下载。

使用现有80 GiB pilot存储预算。

最低磁盘剩余空间保持40 GiB。

如果预计超过预算，
优先减少试验空间范围，
而不是缩短长期研究时间，
或删除核心数据变量。

不要未经批准自动扩大存储预算。

如果某个数据源出现阻塞，
继续执行其他独立任务。

必须分别记录：

- 实际保存文件大小
- 实际网络传输量（如果可测）
- 全量获取估算
- 临时文件占用

不能将估算值报告为实际下载量。


# 10. 数据覆盖及质量检查

必须生成基于manifest的数据覆盖报告。

每条记录至少包含：

dataset_id
product_version
region_id
source_item_id
expected_start_date
expected_end_date
actual_start_date
actual_end_date
expected_time_steps
available_time_steps
missing_time_steps
required_variables
available_variables
spatial_coverage
file_integrity
semantic_validation
quality_metadata_available
status

特别区分：

1. 数据文件已下载。
2. 源文件完整性验证通过。
3. 数据语义验证通过。
4. 所需日期齐全。
5. 所需空间范围齐全。
6. 实际有效观测比例达到研究要求。

文件存在不代表有效科学观测存在。

源产品中的自然缺测需要真实记录。

不要求通过插值制造100%有效观测率。


# 11. 自动化测试

保留现有测试。

新增以下测试：

Test 1:
CVP官方文档类别映射验证。

Test 2:
七期CVP原始文件覆盖验证。

Test 3:
新旧D1数据隔离验证。

Test 4:
旧D1不得进入active dataset统计。

Test 5:
不同CRS、Affine和原点处理验证。

Test 6:
同一MODIS资产不同窗口的缓存隔离验证。

Test 7:
STAC分页完整性验证。

Test 8:
GEE日期及波段排列验证。

Test 9:
完整时间清单与实际文件对照验证。

Test 10:
缺失时间步不得错误标记为COMPLETE。

Test 11:
D5不同产品版本不得静默混合。

Test 12:
已有原始文件不被覆盖或删除。

Test 13:
真实连续pilot数据的完整性验证。

基础设施单元测试允许使用临时测试fixture，
但不得将模拟数据写入科研数据目录。

必须实际运行测试并生成报告。


# 12. Required Deliverables

优先复用现有目录及报告结构。

更新：

README.md
configs/dataset_registry.yaml
configs/data_acquisition.yaml
docs/product_semantics.md

reports/data_acquisition_report.md
reports/data_availability.csv
reports/data_quality_report.md
reports/data_storage_estimate.md
reports/manual_requirements.md
reports/test_report.md

新增：

reports/stage1b_report.md

reports/d1_migration_report.md

reports/d5_version_feasibility.md

reports/forest_spatial_planning_report.md

reports/continuous_pilot_report.md

reports/continuous_pilot_coverage.csv

reports/continuous_pilot_missing_items.csv

reports/continuous_pilot_storage_estimate.md

reports/national_acquisition_estimate.md

元数据：

data/metadata/D1_legacy_status.json

data/metadata/D1_cvp_inventory.csv

data/metadata/D1_cvp_semantics.yaml

data/metadata/D1_cvp_year_coverage.csv

data/metadata/forest_candidate_grid.parquet

data/metadata/pilot_regions.json

data/metadata/continuous_pilot_manifest.jsonl

data/metadata/national_candidate_manifest.jsonl

保留旧阶段的报告和元数据历史。

不要让新D1语义覆盖旧D1的历史证据。


# 13. Execution Order

严格按照以下顺序执行：

Step 1:
检查当前Git状态、已有文件和正在运行的任务。

Step 2:
验证本地CVP数据及官方说明。

Step 3:
完成D1正式迁移。

Step 4:
修复所有旧D1硬编码。

Step 5:
验证D5 V4.0候选产品。

Step 6:
修复MODIS窗口缓存及完整性验证逻辑。

Step 7:
扩展GEE和STAC连续数据下载功能。

Step 8:
建立森林候选空间范围。

Step 9:
选择2—3个代表性pilot区域。

Step 10:
生成连续区域完整下载清单。

Step 11:
核对下载规模和存储预算。

Step 12:
实际执行连续数据下载。

Step 13:
运行数据完整性、时空覆盖及质量验证。

Step 14:
运行全部自动化测试。

Step 15:
生成Stage 1B总结报告。

不要只生成代码、下载计划或报告模板。

必须尽可能获得真实连续数据。

若遇到下载或权限阻塞，
应记录具体原因并继续其他任务。


# 14. 本阶段验收标准

Stage 1B是否完成，
必须分别回答以下问题。

A. D1 migration:

- 七期CVP原始数据是否完整？
- 类别是否有权威说明？
- 新旧D1是否完全隔离？
- 数据是否可以用于空间规划？

B. D5 feasibility:

- V4.0是否可以公开获取？
- 实际版本、语义及许可是否得到确认？
- 是否建议统一切换到V4.0？

C. Acquisition infrastructure:

- 是否支持连续时间下载？
- 是否支持不同空间窗口？
- 是否支持真实manifest驱动的验证？
- 是否通过新增回归测试？

D. Regional continuous data:

- 实际完成了几个试验区域？
- 每个区域包含多少候选森林网格？
- D2是否覆盖1981—2020？
- D3、D4是否覆盖2003—2020？
- 辅助数据是否具有相应空间覆盖？
- 哪些时间步或空间块仍然缺失？
- 实际有效观测情况如何？

E. National feasibility:

- 全国森林区域规模是多少？
- 全国数据预计需要多少存储空间？
- 哪些数据可以直接扩大获取？
- 是否存在尚未解决的科学或工程风险？

最终给出：

STAGE_1B_PASS

STAGE_1B_PARTIAL_PASS

STAGE_1B_FAIL

PASS要求核心D1—D4在已选试验区域内，
达到明确的语义、文件完整性及预期时空覆盖要求。

D5尚未解决时可以报告为控制变量缺口，
但不能声称完整正式研究数据已全部准备完成。

不得因为下载了少数代表年份的文件
就宣布连续数据获取通过。


# 15. Strict Constraints

本轮禁止：

- 联系数据作者
- 增加D11或其他新数据
- 推测未知类别编码
- 混合不同版本林龄产品
- 删除旧项目数据
- 删除旧D1数据
- 重复下载已验证文件
- 盲目下载全国全部MODIS瓦片
- 构造虚假年度森林身份
- 使用模拟科研数据
- 对缺失原始数据进行人为补全
- 训练机器学习模型
- 识别正式干旱事件
- 计算正式森林恢复指标
- 开展生态学假设检验
- 生成科学结论
- 提交原始大型数据文件至Git
- 提交任何认证信息或访问令牌

本阶段只完成数据建设。

不要提前进入Stage 2。


# 16. 最终汇报格式

执行结束后提供：

1. 本轮任务总体完成情况。
2. D1迁移及类别验证结果。
3. D5 V4.0实际可行性。
4. 修改的代码和配置文件。
5. 自动化测试结果。
6. 代表性研究区域及森林样本规模。
7. D1—D10实际数据获取状态表。
8. 各数据的真实时空覆盖率。
9. 缺失数据及具体阻塞原因。
10. 实际磁盘占用。
11. 全国森林区域获取规模估算。
12. 下一阶段是否具备执行条件。

最终明确回答：

我们是否已经拥有一套可以用于后续数据预处理的、
具有长期连续时空覆盖的真实森林生态数据？

如果没有，具体还缺少哪些数据？

所有结论必须依据真实文件、真实下载记录、
原始数据说明和实际验证结果。

不得用计划完成率代替实际数据完成率。