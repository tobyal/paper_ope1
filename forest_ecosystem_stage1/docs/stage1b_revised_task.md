# Stage 1B Revised — Streaming Data Acquisition and Spatial Aggregation

## 1. 任务调整背景

当前正在执行 Stage 1B。

项目目录：

E:\codex_projects\paper_ope1\forest_ecosystem_stage1

原始数据存储目录：

F:\codex_data\forest_ecosystem_stage1\data\raw

本指令是对正在执行的 Stage 1B 的增量调整。

如果与之前的 Prompt 存在冲突，
以本指令中的最新数据获取策略为准。

不要重新开始整个 Stage 1B。
不要重复已经完成的任务。
不要删除已经获取的数据。

根据此前全国原始数据存储估算：

D2 ERA5-Land: 125.25 GiB
D3 MODIS Surface Reflectance: 1378.51 GiB
D4 MODIS GPP: 242.39 GiB

全部数据预计约1.8 TiB。

其中 D3 和 D4 占据绝大部分空间。

但本研究最终使用的是0.1°研究网格，
而不是500 m遥感影像级别的计算机视觉任务。

因此，继续长期保存全部原始遥感影像
不是当前最优的数据建设方案。

现在调整数据获取策略。


## 2. 本轮核心目标

从原来的：

Download -> Raw Storage -> Preprocessing

调整为：

Source Access
-> Native Pixel Reading
-> Quality Control
-> Forest Mask
-> Spatial Aggregation
-> Research-ready Storage

核心目标：

1. 保证原始数据来源可靠。
2. 保证原生像元质量控制正确。
3. 保证长期时序覆盖完整。
4. 保证空间聚合具有生态学合理性。
5. 减少永久保存的原始遥感数据量。
6. 避免大规模重复下载。
7. 形成可复现的结构化研究数据。

不是通过减少观测年份、删除核心变量、
降低数据质量来减少存储空间。

而是通过改变数据获取和处理方式，
减少不必要的原始文件长期存储。


## 3. 首先检查当前任务执行状态

检查：

- 当前 Stage 1B 已完成的任务。
- 当前正在运行的下载任务。
- 当前已经获得的真实数据。
- 当前正在等待的GEE任务。
- 当前F盘空间。
- 已有数据清单。
- 已有代码修改。
- 已有测试结果。
- 已有D1迁移状态。
- 已有D5版本验证状态。

已经完成的正确工作全部保留。

如果当前正在下载某个文件：

允许该文件安全完成并进行完整性验证。

暂缓继续提交大规模原始遥感文件下载任务。

不要强制终止可能导致文件损坏的进程。

不要取消其他项目的GEE任务。

不要删除已有原始文件。

如果已经完成部分连续区域数据下载，
优先使用已有真实数据验证新的处理流程。


## 4. 冻结研究数据体系

继续保留以下10项数据。

D1:
CVP v1.0 中国人工林与天然林分布地图。

D2:
ERA5-Land Daily。

D3:
Terra MOD09A1 Collection 6.1。

D4:
Terra MOD17A2HGF Collection 6.1。

D5:
CAFA Forest Age。
继续验证V4.0候选产品。

D6:
MODIS MCD12Q1 Collection 6.1。

D7:
SRTM GL1。

D8:
MODIS MCD64A1 Collection 6.1。

D9:
Hansen Global Forest Change v1.13。

D10:
TROPOMI SIF。

不增加任何新的数据集。

不更改核心研究目标。

不缩短原定长期时间范围。

不联系数据作者。

不混合不同版本的林龄数据。


## 5. Task A — 保留并完成D1迁移

按照之前的 Stage 1B Prompt 继续完成D1迁移。

新D1本地位置：

E:\codex_projects\paper_ope1\dataset

新D1：

CVP v1.0
DOI: 10.12199/nesdc.ecodb.rs.2024.025

已存在的文档验证依据：

Natural Forest = 2
Planted Forest = 33

NoData = -128

重新核对本地原始说明及文件哈希。

新D1覆盖：

1990, 1995, 2000, 2005, 2010, 2015, 2020

旧D1全部保留，但不得进入正式科学分析。

特别注意：

CVP七期地图的原始栅格原点和范围存在差异。

必须基于地理坐标进行空间匹配。

不能直接按原始数组索引进行比较。

不能使用双线性插值处理分类编码。

不能将NoData直接解释为非森林。

不能将五年一期的森林地图伪造为逐年观测。


## 6. Task B — 建立统一研究空间网格

### 6.1 目标网格

使用ERA5-Land实际原生0.1°网格。

依据之前已验证的：

- CRS
- Affine transform
- Grid origin
- Pixel dimensions

不要自行构造存在半像元偏移的网格。

为每个研究网格生成稳定的：

grid_id
longitude
latitude
grid_row
grid_col
grid_area_m2

### 6.2 建立森林空间映射关系

使用经过验证的CVP地图，
建立原始森林分类栅格与研究网格之间的关系。

每个研究网格分别记录：

planted_mapped_area
natural_mapped_area
total_mapped_forest_area
unknown_or_nodata_area
total_grid_area

以及：

planted_share_of_mapped_forest
natural_share_of_mapped_forest
mapped_forest_fraction

必须明确每个比例的分母。

不能将森林类型占比与整个网格的森林覆盖率混淆。

使用地理交叠面积计算，
或者使用经过误差验证的空间聚合近似方法。

注意CVP是1 km分类地图，
不能声称获得了500 m或30 m精度的森林身份。

### 6.3 历史森林范围

用于数据获取的候选范围，
可以使用相关森林地图的空间并集。

但是：

空间下载规划与正式森林样本定义必须分离。

禁止使用2020年森林身份直接定义
2003—2020年所有历史事件的森林身份。

对于本轮基础数据聚合，
记录实际使用的forest_map_year。

在仅有年度标识而没有准确观测日期时，
优先使用观测期之前最近一期的森林地图，
作为暂定森林空间分组。

标记森林身份的不确定性及地图时间间隔。

不能将这种分组解释为真实年度森林分类。


## 7. Task C — 重新设计D3数据获取方式

这是本轮最重要的优化任务。

D3:

Terra MOD09A1 Collection 6.1

STAC Collection:

modis-09A1-061

时间范围：

2003—2020

时间尺度：

8-day composite

继续使用之前已经验证的六个资产：

sur_refl_b01
sur_refl_b02
sur_refl_b03
sur_refl_qc_500m
sur_refl_state_500m
sur_refl_day_of_year


### 7.1 不再默认保存全部原始波段影像

优先采用：

STAC Discovery
-> Signed COG Access
-> Native Window Reading
-> Pixel-level QA
-> EVI Calculation
-> Forest Area Aggregation

利用现有Planetary Computer接口。

使用rasterio等工具直接读取源COG
中研究区域需要的原生窗口。

优先在内存中完成处理。

如果数据量过大，
允许采用分块临时文件处理。

不要默认保存全国所有完整MODIS瓦片。

不要针对每个0.1°网格重复读取同一源数据块。

应按照：

source_item
source_tile
observation_date

组织批量读取任务。

同一个源窗口尽可能一次读取，
服务于多个相邻研究网格。


### 7.2 在原生像元尺度进行质量控制

必须先读取：

反射率波段
反射率质量标记
状态质量标记
观测日序

在计算EVI之前：

- 识别NoData。
- 识别填充值。
- 检查有效数值范围。
- 根据官方QC说明筛选。
- 识别云、雪等影响。
- 核对实际观测日期。

质量控制规则必须来自对应版本的官方文档。

禁止将其他MODIS产品的QC规则直接套用。

禁止通过降低QA标准人为提高有效观测率。

保存质量控制配置及版本。

保留必要的像元级代表性样本，
用于后续质量控制复核。


### 7.3 计算EVI

在应用正确的反射率比例因子后，
使用标准EVI公式：

EVI = 2.5 * (NIR - RED) /
      (NIR + 6 * RED - 7.5 * BLUE + 1)

必须在有效原生像元上计算EVI。

禁止先计算整个研究网格的平均反射率，
再用平均反射率计算EVI。

因为EVI是非线性函数，
这两种操作并不等价。

比例因子只应用一次。

检查异常分母和无效结果。

不要为了使数据看起来正常而随意截断EVI。


### 7.4 聚合至研究网格

对每个观测日期，
将通过质量控制的原生EVI像元
与森林分类区域进行空间匹配。

分别计算：

人工林区域EVI
天然林区域EVI

使用合理的面积权重。

对于混合森林网格：

不能直接使用整个0.1°网格的EVI，
同时将其作为人工林和天然林各自的观测。

输出应包含：

grid_id
date
forest_type
forest_map_year
evi_weighted_mean
evi_weighted_std
evi_valid_pixel_count
evi_valid_area_m2
evi_target_area_m2
evi_valid_area_fraction
evi_observation_doy_min
evi_observation_doy_max
evi_observation_doy_mean
qa_rejected_pixel_count

保留用于重新核验聚合结果的：

weighted_sum
weight_sum
weighted_sum_of_squares

记录实际合成周期及观测日信息。


### 7.5 D3最终存储

正式研究数据建议保存为：

data/processed/stage1b/evi/

采用Parquet分区文件或合理的Zarr结构。

优先使用按年份组织的分区数据。

不要为每个网格、日期生成一个小文件。

保留：

- 原始产品版本。
- 源STAC Item ID。
- 原始Asset名称。
- 实际读取窗口。
- 原生Affine。
- QC规则版本。
- 源ETag或发布方校验信息。
- 聚合代码版本。
- 最终文件SHA-256。

不存在发布方校验和时，明确记录缺失，
不要自行伪造。

保证能够根据记录重新获取源数据，
并复现处理结果。


## 8. Task D — 重新设计D4 GPP获取方式

D4:

Terra MOD17A2HGF Collection 6.1

STAC Collection:

modis-17A2HGF-061

时间范围：

2003—2020

资产：

Gpp_500m
Psn_QC_500m

采用与D3一致的流式获取架构。

Source COG
-> Native Window
-> Quality Control
-> Scale Conversion
-> Forest Spatial Aggregation


### 8.1 GPP质量控制

正确使用产品的：

- 原始整数值。
- Scale factor。
- NoData。
- Fill values。
- Psn_QC。
- Actual composite period。

GPP是合成周期累计生产力。

不能解释为单日观测值。

不能将原始GPP值未经单位转换
直接作为科学研究结果。

注意MOD17A2HGF包含缺失输入填补过程。

不能将所有产品估计值
描述为直接测量的真实光合作用。


### 8.2 空间聚合

与D3使用一致的：

- 目标网格。
- 森林类型定义。
- 森林空间支持范围。
- 森林地图参考年份。
- 面积权重定义。

分别计算人工林和天然林GPP。

输出：

grid_id
date
period_start
period_end
period_days
forest_type
forest_map_year
gpp_weighted_mean
gpp_weighted_std
gpp_valid_pixel_count
gpp_valid_area_m2
gpp_target_area_m2
gpp_valid_area_fraction
qa_rejected_pixel_count

GPP面积加权均值保持单位：

kg C / m² / composite period

不得将不同面积的像元生产力值
直接求和并仍然使用原单位。

如果未来需要总碳同化量，
应使用对应有效面积进行单位转换。


### 8.3 D3与D4的一致性

检查：

- 网格位置。
- 森林类型。
- 源产品空间变换。
- 合成周期。
- 有效森林面积。
- 有效观测比例。

分别保存EVI和GPP自身有效观测结果。

同时在试验区域验证：

EVI与GPP共同有效空间支持范围
是否能够得到可靠的配对聚合值。

避免因为两者使用了不同森林区域，
产生人为的生态功能不一致性。

不得通过插值伪造完全同步的观测。

本轮不计算GPP异常值、
干旱恢复时间或生产力损失。


## 9. Task E — 优化D2 ERA5-Land存储

D2仍然保留原定时间范围：

1981—2020

日尺度。

保留七个核心原始变量：

temperature_2m
dewpoint_temperature_2m
total_precipitation_sum
surface_solar_radiation_downwards_sum
volumetric_soil_water_layer_1
volumetric_soil_water_layer_2
volumetric_soil_water_layer_3

继续使用现有GEE授权及下载执行器。

但无需保存与研究森林区域完全无关的
大范围气象栅格。

使用经过验证的候选森林研究网格，
提取对应原生气象数据。

由于ERA5-Land本身就是目标0.1°尺度，
无需进行额外空间降采样。

推荐存储：

Parquet或Zarr。

每条记录：

grid_id
date
temperature_2m
dewpoint_temperature_2m
total_precipitation_sum
surface_solar_radiation_downwards_sum
volumetric_soil_water_layer_1
volumetric_soil_water_layer_2
volumetric_soil_water_layer_3

同一个grid_id只保存一份日尺度气象数据。

人工林和天然林共享该区域气象观测。

不能将共享气象值解释为
分别观测到的人工林和天然林根区水分。

本轮保留日尺度数据，
暂不计算土壤水分百分位数或干旱事件。

验证14610个预期日时间步。


## 10. Task F — 其他数据集处理策略

### D5: Forest Age

继续执行V4.0版本可行性验证。

保留V2.0的2019年文件。

不得混合两个版本。

本轮不因林龄数据阻塞核心数据获取。

### D6: Vegetation Type

获取研究区域需要的2003—2020年数据。

后续可以保存每个研究网格、
各森林类型对应的植被类别面积比例。

禁止计算分类编码的数值平均值。

### D7: Terrain

仅获取研究区域相交的必要地形瓦片。

因为是静态数据，
不需要重复按年份存储。

可以保留研究区域内的原始瓦片。

### D8: Burned Area

读取必要月度原生窗口。

保存火灾日期、有效观测区域、
森林区域燃烧面积及质量信息。

不得将缺失观测解释为无火灾。

### D9: Forest Loss

仅获取必要的Hansen瓦片。

保留森林损失年份和有效数据掩膜。

森林覆盖损失不等同于采伐或干旱死亡。

本轮不对损失原因进行推断。

### D10: SIF

2018—2020年的文件已下载完成。

不重新下载。

后续只提取研究区域对应数据。

保留原始全球NetCDF文件。

2018年1—4月保持真实缺测。


## 11. Task G — 建立流式数据处理框架

优先扩展已有代码，
不要重写整个Stage 1工程。

建议模块：

scripts/data_acquisition/
    stream_stac.py
    native_quality_control.py
    forest_spatial_index.py
    aggregate_evi.py
    aggregate_gpp.py
    extract_era5.py
    verify_aggregation.py
    build_research_dataset.py

如果已有等价模块，
优先复用已有实现。

处理框架需要支持：

- 原生COG窗口读取。
- 空间窗口唯一缓存标识。
- 按时间分块处理。
- 按瓦片批量处理。
- 有限并发。
- 失败重试。
- 临时访问令牌更新。
- 任务断点恢复。
- 聚合结果完整性验证。
- 真实manifest覆盖检查。
- 原始产品版本检查。
- 数据处理配置版本检查。

对于已经完成的处理任务，
只有当以下条件全部一致时才可以跳过：

源产品版本一致。
源文件标识一致。
原生窗口一致。
研究空间网格一致。
森林掩膜版本一致。
QC规则版本一致。
聚合方法一致。
输出文件哈希一致。

不能仅因为输出文件存在就跳过处理。


## 12. Task H — 原始数据保留策略

将数据分为三个层次。

Level 1: Representative Raw Data

保留代表性的原始数据文件，
用于复现及算法验证。

包括：

已有Stage 1A原生样本。
本轮用于聚合对照的原始窗口。
不同森林区域的代表性原始数据。
异常情况对应的原始数据证据。

Level 2: Temporary Source Cache

本轮新产生的临时源数据缓存。

允许在完成：

数据质量控制
空间聚合
数值验证
来源记录
输出文件校验

之后，清理明确标记为临时、
可重新获取且已经通过验证的缓存。

处理失败时保留必要现场。

禁止清理：

旧项目数据。
旧D1数据。
已存在的原始数据。
用户手动下载的数据。
D5已取得的数据。
D10完整验证数据。
未完成验证的必要源文件。

Level 3: Research-ready Dataset

长期保存：

研究网格数据。
森林分类及空间属性。
长期气象时间序列。
EVI时间序列。
GPP时间序列。
辅助控制变量。
扰动观测。
质量控制统计。
数据来源及处理记录。

研究数据采用结构化存储。

注意：

删除临时原始窗口后，
如果未来修改QA规则或森林掩膜，
可能需要重新读取源产品。

不得声称聚合数据可以无损恢复全部原始像元。


## 13. Task I — 新旧处理方式对照实验

不要直接在全国范围运行新方法。

首先使用Stage 1A或当前Stage 1B
已经取得的真实原始数据。

对照两种方法。

Method A:

先保存原始窗口，
再离线进行质量控制和空间聚合。

Method B:

直接读取原生窗口，
在内存或临时缓存中进行质量控制和聚合，
只长期保存结构化结果。

必须使用相同的：

- 原始源数据。
- 研究网格。
- 森林掩膜。
- QA规则。
- 面积权重。
- 聚合计算方法。

比较：

1. EVI有效像元数量。
2. GPP有效像元数量。
3. 有效观测面积。
4. 加权聚合结果。
5. QC结果。
6. 空间覆盖。
7. 时间覆盖。
8. 实际网络传输量。
9. 永久保存数据大小。
10. 临时峰值磁盘占用。
11. 峰值内存。
12. 运行时间。

对于数值结果，
应在明确记录的浮点容差内一致。

如果不一致：

定位具体原因。

不能为了减少存储空间而接受
未经解释的科学数据变化。


## 14. Task J — 完成连续区域数据

继续沿用Stage 1B已选择的代表性区域。

如果之前尚未完成区域选择，
仍然根据CVP真实森林分布选择2—3个区域。

不需要重新选择已经合理确定的区域。

优先完成这些区域：

D2: 1981—2020连续气象数据。
D3: 2003—2020连续EVI数据。
D4: 2003—2020连续GPP数据。

以及相应的D6—D9辅助数据。

重点从原来的：

连续原始文件下载完成率

调整为：

连续有效研究数据建设完成率。

必须区别：

- 预期时间步。
- 实际源产品时间步。
- 成功读取的时间步。
- 成功聚合的时间步。
- 具有有效观测的时间步。
- 具有足够有效森林面积的时间步。

不要求自然缺测必须被填满。

对缺失时段保留真实缺失记录。

保留原来的80 GiB pilot预算约束，
并检查当前已经占用的预算及剩余空间。

不自行增加存储预算。

若已经获得某些区域的完整原始数据，
直接复用这些数据完成聚合，
不要重新联网下载。


## 15. 最终研究数据组织

建议数据结构：

data/
    raw/
        forest_type_cvp/
        representative_samples/
        ...

    cache/
        stac_windows/
        temporary_exports/

    processed/
        stage1b/
            forest_grid/
            era5_daily/
            evi_8day/
            gpp_8day/
            forest_attributes/
            disturbances/
            quality_control/

    metadata/
        dataset_registry.yaml
        forest_spatial_index.parquet
        processing_manifest.jsonl
        source_provenance.jsonl
        coverage_report.csv

实际目录可以根据现有项目结构调整。

不要因为本指令的目录示例，
移动或删除已经验证的原始数据。

保持已有data/raw目录链接正确。


## 16. Task K — 重新估算全国数据规模

在连续区域数据获得后，
根据实际处理结果重新估算全国研究规模。

不能直接继续使用此前1.8 TiB
作为最终研究数据的存储需求。

分别估算：

1. 全国有效森林研究网格数量。
2. 人工林和天然林空间分组数量。
3. 每年EVI时间步数量。
4. 每年GPP时间步数量。
5. 气象日时间步数量。
6. 预计结构化数据行数。
7. 永久保存空间。
8. 临时峰值空间。
9. 原始数据读取及网络传输量。
10. 预计处理资源消耗。

必须依据实际代表性区域的测量结果。

不能只根据单个瓦片推断全国真实规模。

考虑不同区域森林覆盖率、
遥感有效观测率和源文件压缩率差异。

注意：

减少永久磁盘存储量，
不一定等比例减少网络传输量。

COG仍可能需要读取完整压缩块，
因此必须分别报告：

Network transfer volume
Persistent storage volume
Peak temporary storage volume

本轮只生成经过验证的全国扩展方案。

不自动启动全国全量数据获取。


## 17. Required Deliverables

在现有Stage 1B报告基础上新增：

reports/stage1b_revised_report.md

reports/streaming_pipeline_validation.md

reports/raw_vs_streaming_comparison.csv

reports/aggregation_quality_report.md

reports/continuous_research_data_coverage.csv

reports/revised_national_storage_estimate.md

reports/data_processing_provenance.md

数据输出：

data/processed/stage1b/

处理记录：

data/metadata/processing_manifest.jsonl

data/metadata/source_provenance.jsonl

所有报告必须根据真实执行结果生成。


## 18. 自动化测试

在之前Stage 1B测试基础上增加：

Test 1:
原始文件读取与流式读取数值一致。

Test 2:
EVI比例因子只应用一次。

Test 3:
EVI必须先在原生像元尺度计算，
再进行空间聚合。

Test 4:
GPP比例因子、单位和合成周期正确。

Test 5:
不同空间窗口不会发生缓存冲突。

Test 6:
QA无效像元不会进入聚合计算。

Test 7:
NoData不会被解释为0。

Test 8:
人工林与天然林空间分组正确。

Test 9:
面积加权聚合结果正确。

Test 10:
EVI和GPP共同空间支持范围正确。

Test 11:
历史森林地图不会被未来年份标签污染。

Test 12:
流式处理失败后能够恢复。

Test 13:
输出数据和来源记录可以一一对应。

Test 14:
临时缓存清理不会影响已有原始数据。

Test 15:
真实连续时空覆盖验证。

必须运行测试并保存结果。


## 19. 最新执行顺序

Step 1:
检查正在执行的Stage 1B实际状态。

Step 2:
保留此前所有正确的执行结果。

Step 3:
完成尚未完成的D1迁移及D5验证。

Step 4:
建立统一研究网格和森林空间索引。

Step 5:
实现D3、D4流式数据处理。

Step 6:
使用已有真实数据进行新旧方法对照。

Step 7:
修复聚合、质量控制和缓存问题。

Step 8:
通过数值一致性及科学语义验证。

Step 9:
完成代表性区域长期连续研究数据。

Step 10:
进行完整性、时间覆盖和空间覆盖审计。

Step 11:
重新估算全国森林区域数据规模。

Step 12:
生成Stage 1B Revised最终报告。

不要因为收到新Prompt重新执行全部旧任务。

不要仅生成代码和报告模板。

必须实际运行和验证新的数据处理方法。


## 20. 本轮允许与禁止的操作

本轮新增允许：

- 原生像元质量控制。
- 反射率比例因子转换。
- 原生像元EVI计算。
- GPP单位转换。
- 森林空间掩膜。
- 面积加权空间聚合。
- 结构化时序数据建设。
- 必要的临时缓存清理。

本轮仍然禁止：

- 新增数据集。
- 改变研究目标。
- 缩短核心数据时间跨度。
- 联系作者。
- 猜测类别语义。
- 混合不同产品版本。
- 删除已有原始数据。
- 对原始缺测进行人为补全。
- 正式干旱事件识别。
- 生态异常值分析。
- 生态恢复时间分析。
- 科学假设检验。
- 机器学习模型训练。
- 生成科学结论。
- 未经审核的全国全量下载。


## 21. 最终验收标准

最终必须回答：

1. D1是否已经完成正式替换？
2. D5是否找到可行的版本替代方案？
3. D3和D4是否实现流式获取？
4. 新旧处理方法是否具有数值一致性？
5. 数据质量控制是否可靠？
6. 已有原始数据是否得到保护？
7. 当前连续研究区域有多少网格？
8. 核心数据时间跨度是否完整？
9. 实际有效观测比例是多少？
10. 新方案减少了多少永久存储空间？
11. 实际网络传输量是多少？
12. 临时峰值空间是多少？
13. 全国研究数据预计需要多大空间？
14. 是否具备扩大至全国森林区域的条件？

最终给出：

STAGE_1B_REVISED_PASS

STAGE_1B_REVISED_PARTIAL_PASS

STAGE_1B_REVISED_FAIL

PASS必须建立在真实连续数据、
可靠质量控制、正确空间聚合及可复现结果之上。

不能仅凭下载器实现成功，
或少量日期的聚合结果，
宣布整个长期数据集已经完成。