# Stage 1C — Final Research Dataset Construction

## 1. 项目背景

项目根目录：

E:\codex_projects\paper_ope1

工作目录：

E:\codex_projects\paper_ope1\forest_ecosystem_stage1

原始数据存储目录：

F:\codex_data\forest_ecosystem_stage1\data\raw

目标期刊：

Forest Ecosystems

母论文：

Understanding flash drought variations in China's planted
and natural forests through machine learning
counterfactual analysis

DOI:
10.1016/j.fecs.2026.100462

研究目标：

研究历史干旱经历与中国人工林、天然林
干旱后生态功能恢复之间的关系。

核心动态指标：

- Soil Moisture
- EVI
- GPP

Stage 1B Revised 已经通过验收。

目前已完成两个区域、50个研究网格的
长期连续数据处理，以及38项自动化测试。

当前阶段不再重复进行小规模下载实验。

本轮目标是建设最终正式研究数据集，
完成后冻结数据边界，再进入科学实验阶段。


## 2. 总体执行原则

本轮不是新的Pilot实验。

在必要工程问题得到解决后，
直接执行全国符合研究标准的森林数据建设。

不要人为限定200、500或1000个测试网格。

不要为了凑样本数量纳入不符合标准的网格。

不要追求没有研究价值的全部原始影像。

继续使用已验证的流式处理、空间聚合、
质量控制、来源记录和断点恢复框架。

尽可能复用已有代码和真实数据。

不得删除已有原始数据。

不联系数据作者。

不增加新的数据产品。

不训练模型。

不开展生态学假设检验。

不根据生态响应结果筛选研究区域。


## 3. 冻结数据体系

继续使用以下数据产品：

D1: CVP v1.0
D2: ERA5-Land Daily
D3: MOD09A1.061
D4: MOD17A2HGF.061
D5: CAFA Forest Age
D6: MCD12Q1.061
D7: SRTM GL1
D8: MCD64A1.061
D9: Hansen Global Forest Change v1.13
D10: TROPOMI SIF

D5需要完成最终版本及使用条件决策。

除此之外，不更换已经验证的数据产品。

同一产品不同官方分发渠道允许用于
数据完整性核对及来源修复。

不得以其他GPP产品直接替换D4。


## 4. 冻结空间与时间范围

Study region:

China forest study domain represented by CVP.

Target spatial grid:

ERA5-Land native 0.1-degree grid.

Climate data:

1981-01-01 to 2020-12-31.

Historical drought study:

1990-2020.

Main ecological observations:

2003-2020.

Forest identity:

1990, 1995, 2000, 2005,
2010, 2015, 2020.

Annual forest attributes:

2003-2020.

Fire:

2000-11 to 2020-12.

Forest loss:

2001-2020.

SIF validation:

2018-05 to 2020-12.

不扩展至2021年及以后。

所有原始时间边界和真实缺测必须保留。


## 5. Task A — 全国森林研究范围构建

使用已经验证的CVP七期森林地图。

Natural forest = 2
Planted forest = 33
NoData = -128

当前全国候选数据：

- 50,238个至少包含森林像元中心的网格。
- 63,131个保守空间候选网格。

上述数字不是正式科学样本数。

对全国候选网格执行真实地理面积交叠计算。

禁止使用中心点近似结果直接替代最终面积。

保留原生ERA5网格及稳定grid_id。

计算：

- total_grid_area
- natural_mapped_area
- planted_mapped_area
- total_mapped_forest_area
- unknown_or_nodata_area
- mapped_forest_fraction
- planted_share_of_mapped_forest
- natural_share_of_mapped_forest

增加此前相邻两期森林地图的
同类型地理交叠面积及稳定比例。

注意：

NoData不等同于已确认非森林。

不同年度CVP原点和空间范围不同，
禁止直接按数组索引计算交集。


### 5.1 初始研究范围筛选

建议初始配置：

minimum_mapped_forest_fraction: 0.30

minimum_target_type_fraction_of_grid: 0.10

minimum_target_type_area_km2: 5

分别统计人工林和天然林候选分组。

允许同一个网格同时包含两类森林。

在尚未查看生态响应结果的条件下，
对不同森林面积阈值进行样本规模审计。

例如：

森林覆盖率20%、30%、50%。

根据实际森林空间分布及两类森林覆盖，
确定并冻结最终获取范围。

不得根据EVI/GPP下降或恢复结果调整范围。

保存筛选前后的样本统计和排除原因。

不能通过提高样本数量来牺牲森林身份可靠性。


### 5.2 历史森林身份

继续采用严格早于观测年份的CVP地图。

获取空间范围可以使用历史地图并集。

但不能使用未来森林身份定义过去样本。

保留：

forest_map_year
previous_forest_map_year
historical_stability_fraction
forest_map_age_years
forest_identity_uncertainty

记录森林地图切换年份。

不要伪造逐年森林分类。

不要声称五年一期的地图可以证明
期间完全没有森林转换。


## 6. Task B — 全国扩展前的必要工程修复

检查现有：

build_research_dataset.py
acquire_pilot_auxiliary.py
aggregate_evi.py
processing_store.py
coverage_validation.py

重点解决：

### B1. 跨MODIS瓦片共同支持

当前EVI/GPP共同支持数据主要在
单瓦片区域完成验证。

实现多个原生瓦片的正确归并。

使用加权和、权重和、加权平方和等
充分统计量进行聚合。

不能简单平均各瓦片均值。

不能重复计算重叠像元面积。

检查同一grid_id/date/forest_type
最终仅存在唯一科学记录。

### B2. D8跨瓦片归并

确保多个瓦片对应同一研究网格时，
有效观测面积和燃烧面积正确合并。

禁止重复记录。

### B3. 2014 GPP质量缺口

当前东北和东南两个试验区，
2014年前25期均无通过QA的有效像元。

执行：

1. 检查多个地理区域的同年GPP质量层。
2. 检查其他年份是否存在类似缺口。
3. 尝试核对NASA同版本原始HDF产品。
4. 比较相同瓦片、日期及生产批次。
5. 区分真实源质量问题与分发转换问题。
6. 记录缺失范围和修复结果。

若无法访问NASA原始产品，
明确记录授权或网络限制。

若确认缺口无法修复，
保留真实缺测，不填零、不放宽QA。

不得删除相应年份的气象或历史干旱数据。

完成必要真实跨瓦片边界测试。

这些测试只是正式扩展的工程门槛，
不再建立另一个独立Pilot项目。


## 7. Task C — 全国D2气象数据建设

获取全部符合研究范围的ERA5原生网格。

时间范围：

1981-2020。

14610个预期日时间步。

保留原始七个变量：

temperature_2m
dewpoint_temperature_2m
total_precipitation_sum
surface_solar_radiation_downwards_sum
volumetric_soil_water_layer_1
volumetric_soil_water_layer_2
volumetric_soil_water_layer_3

新增基础派生字段：

temperature_c
precipitation_mm
solar_radiation_mj
vpd_kpa
rootzone_soil_moisture

根区土壤水分：

0.07 * layer_1
+ 0.21 * layer_2
+ 0.72 * layer_3

VPD采用有明确来源的饱和水汽压公式。

记录日平均温度和露点计算VPD的近似性质。

保留原始单位及原始变量。

进一步生成五天水文气象序列。

明确闰年、年末时间段及缺测处理规则。

五天平均值不能跨越未经记录的缺失时间段。

本轮不进行正式土壤水分百分位数建模、
干旱事件识别或恢复分析。


## 8. Task D — 全国D3/D4生态时间序列

继续使用已经验证的流式框架。

D3:

MOD09A1.061

D4:

MOD17A2HGF.061

时间范围：

2003-2020。

每个森林分组预期828个合成起始日期。

按照原生MODIS瓦片和压缩块组织读取任务，
避免逐研究网格重复下载相同源数据。

必须保留：

- 原生QA结果
- 比例因子
- 原始时间支持
- 实际合成周期
- 森林空间交叠面积
- 有效森林面积
- 有效像元数量
- 源产品及生产批次
- 源窗口标识
- 聚合代码及配置版本

EVI必须先在原生有效像元计算，
再执行面积加权聚合。

GPP保留原始合成周期累计量。

额外生成考虑实际period_days的日均生产力，
但不得将其解释为每天独立观测。

同时保留：

A. EVI独立聚合数据。
B. GPP独立聚合数据。
C. EVI/GPP共同有效空间支持数据。

处理年末EVI与GPP时间支持差异。

主质量报告阈值：

minimum_valid_forest_area_fraction: 0.50

低覆盖记录仍保存。

保留实际面积比例，
支持后续30%、50%、70%阈值敏感性分析。

不因自然云雪缺测删除整个研究网格。

不对缺测生态变量进行人为补全。

记录跨森林地图切换的时间位置。

注意每期共同有效空间支持
不等于整个长期序列始终使用相同有效像元。


## 9. Task E — 最终解决D5林龄

当前CAFA V4.0的18个目标年度文件
已经完成公开访问探测。

代表性2019文件已经取得并验证。

优先核查：

https://api.figshare.com/v2/articles/24464170/versions/5

以及发布方正式年度共享目录。

核实V4.0科研使用条件及引用要求。

不得用V2.0论文的许可直接代替V4.0数据许可。

如果V4.0使用条件和数据语义得到确认：

统一采用2003-2020年的V4.0数据。

获取全部18个年度。

按原生栅格块执行森林区域面积聚合。

生成：

forest_age_mean
forest_age_std
forest_age_p25
forest_age_median
forest_age_p75
forest_age_valid_area
forest_age_valid_fraction
forest_age_source_year

保留非森林、扰动当年和NoData的准确语义。

记录历史林龄回溯估计及未来信息风险。

林龄定位为敏感性控制变量。

如果V4.0使用条件无法确认：

将D5明确标记为NOT_ADOPTED。

保留已获取的代表性文件。

不得阻塞其他正式数据建设。

不得混用V2.0和V4.0。

不得联系作者。

不得引入新的林龄数据产品。


## 10. Task F — D6/D7/D8/D9完整辅助数据

### D6 Forest Vegetation Type

获取全部研究网格2003-2020年的年度数据。

按森林类型分别计算：

植被类别面积
植被类别面积比例
有效分类面积
未知分类面积

禁止平均分类编码。

保留年度产品的回填和重标记限制。


### D7 Terrain

获取正式研究区域所需SRTM瓦片。

核查未匹配的候选瓦片是否属于：

非陆地
产品覆盖边界
真实缺失

不得虚构文件或填零。

在适当的米制或真实地表距离定义下计算：

elevation_mean
elevation_std
slope_mean

再进行目标森林区域面积聚合。

不能直接把经纬度差当作米制距离。


### D8 Fire

获取2000-11至2020-12月度记录。

生成：

burned_area
burned_fraction
valid_observed_area
unobserved_area
burn_date_information

完成跨瓦片正确归并。

缺失观测不等于没有火灾。


### D9 Forest Loss

获取正式研究区域必要Hansen瓦片。

处理2001-2020年森林损失信息。

生成：

annual_loss_area
annual_loss_fraction
valid_land_area
unknown_area

保留原始损失年编码。

记录同年扰动日期不可精确确定的限制。

不推断森林损失原因。

不提前删除发生干旱后森林损失的样本。


## 11. Task G — D10 SIF正式验证数据

复用已取得的三个年度NetCDF文件。

不重复下载。

完成：

1. 原始单位和比例因子转换。
2. 研究空间范围提取。
3. 与ERA5研究网格的面积匹配。
4. 观测数量及云量统计。
5. 实际时间支持核验。
6. 与EVI/GPP合成周期的关联准备。
7. 目标网格森林覆盖及空间混合程度记录。

不要将粗尺度SIF直接拆分成
人工林和天然林各自独立的观测值。

2018年1-4月保留真实缺测。

SIF仅用于后续验证，
不扩展成独立科学研究方向。


## 12. Task H — 最终研究数据组织

建议统一输出至：

data/processed/final_research_dataset_v1/

大型数据继续存放于合理的F盘目录，
通过项目配置或目录链接访问。

避免Git仓库或E盘出现不必要的重复大文件。

建立七张逻辑数据表：

1. forest_grid_attributes
2. climate_daily
3. hydrology_pentad
4. ecological_timeseries
5. forest_annual_attributes
6. disturbance_history
7. sif_validation

使用分区Parquet等结构化格式。

统一关联键：

grid_id
forest_type（适用时）
date
period_start
period_end
forest_map_year

不同时间尺度可以保留独立数据表。

不要求将日、月、年数据强制拼成一张巨表。

建立可复用的数据关联接口。

检查：

- 主键唯一性
- 外键一致性
- 时间覆盖
- 空间覆盖
- 单位一致性
- 缺失值语义
- 版本一致性
- 森林身份一致性
- 目标面积与有效面积关系

所有数据必须可追溯至真实源文件。


## 13. Task I — 全国正式数据获取与资源控制

本轮正式扩展到全部满足冻结规则的森林网格。

先完成全国空间清单及资源估算。

不再停留于只生成计划。

建议本阶段项目总存储预算：

250 GiB。

包含已保留原始数据、结构化数据、
检查点、元数据和必要临时空间。

最低磁盘剩余空间：

40 GiB。

继续采用：

- 流式读取
- 原生块去重
- 有界并发
- 分区域及年份执行
- 可恢复检查点
- 已验证数据跳过
- 有限重试
- 真实数据来源记录

控制GEE请求规模及任务配额。

不得擅自取消其他项目的任务。

超过预算、配额或出现严重源质量问题时，
安全停止受影响任务并保留检查点，
继续不受影响的独立任务。

不得通过缩短研究年份、
擅自减少核心变量或删除已有数据来满足预算。

只有本轮新建、明确标记为临时、
可重新获取且完成验证的缓存才可清理。


## 14. Task J — 正式数据集质量验收

不能只使用文件数量判断完成状态。

必须进行全国逐网格、逐森林类型、
逐年份及时间步覆盖审计。

分别报告：

- 候选网格数
- 正式研究网格数
- 人工林有效网格数
- 天然林有效网格数
- 混合森林网格数
- 各区域森林类型分布
- 各年份有效目标面积
- EVI有效观测率
- GPP有效观测率
- EVI/GPP共同支持观测率
- 连续缺测长度分布
- 系统性缺测范围
- 辅助控制变量覆盖率

区分：

处理日历完整
源观测存在
观测通过QA
达到有效面积要求

这些概念不能混淆。

按照预定义地理区域和空间块报告样本分布。

参考母论文各气候区两类森林样本要求，
检查每个预定比较区域是否拥有足够的
两类森林独立空间网格。

100个网格/类可以作为覆盖预警参考，
不是统计显著性的保证。

不通过重复记录增加有效样本数。

不根据生态响应效应大小选择区域。

可进行数据可用性审计，
但不开展生态学假设检验。


## 15. Task K — 数据集冻结

所有正式处理完成后，生成：

data/metadata/final_dataset_v1/

至少包含：

dataset_registry.yaml
research_boundary.yaml
spatial_grid_registry.parquet
variable_dictionary.yaml
source_provenance.jsonl
processing_manifest.jsonl
data_quality_summary.csv
temporal_coverage.csv
spatial_coverage.csv
missing_observations.csv
dataset_checksums.json
dataset_version.json

冻结：

- 数据产品及版本
- 时间范围
- 空间范围
- 森林类型定义
- 原生网格
- 样本筛选规则
- QA规则
- 变量单位
- 空间聚合方法
- 数据缺失处理方式
- 代码版本

生成正式报告：

reports/stage1c_final_report.md

reports/final_dataset_readiness.md

reports/national_data_coverage.md

reports/national_forest_sample_statistics.csv

reports/final_data_quality_report.md

reports/final_storage_report.md

reports/final_dataset_limitations.md

正式实验默认只读取冻结版本。

后续确实需要修复数据时，
通过明确的版本更新处理，
不静默覆盖正式数据集。


## 16. 最终验收标准

必须根据实际结果给出：

FINAL_DATASET_READY

或：

FINAL_DATASET_PARTIAL

或：

FINAL_DATASET_NOT_READY

READY至少要求：

1. D1全国正式研究范围已经冻结。

2. D2完成所需网格的长期日尺度数据。

3. D3、D4完成正式森林分组的
   全部预期合成周期处理与缺测审计。

4. EVI/GPP共同支持数据建设完成。

5. D6-D9辅助数据完成正式空间对齐。

6. D10完成既定验证范围的数据处理。

7. D5已经作出明确的采用或不采用决定，
   不能继续以不明确状态进入正式实验。

8. 跨瓦片归并通过真实数据验证。

9. 系统性源质量缺口得到调查及记录。

10. 两类森林具有足够且合理分布的
    有效观测基础。

11. 所有输出可通过主键和时间支持关联。

12. 完成来源、配置、版本及文件完整性冻结。

READY不要求每一个自然观测均有效。

但是未完成处理的时间步不能冒充自然缺测。

如果真实有效生态观测严重不足，
不得仅凭处理日历完整宣布研究数据就绪。

此时报告具体科学数据限制。


## 17. Strict Constraints

本轮禁止：

- 再建立一个独立的小规模试验项目。
- 新增其他数据集。
- 联系数据作者。
- 重复获取已验证的数据。
- 删除已有原始数据。
- 推测未知类别编码。
- 混合林龄版本。
- 使用未来森林身份定义历史样本。
- 人为补全原始缺失数据。
- 依据生态响应结果改变研究范围。
- 开展正式干旱恢复分析。
- 训练机器学习模型。
- 开展生态学假设检验。
- 宣布尚未验证的生态学结论。
- 将大型原始数据或认证信息提交至Git。

本轮唯一核心目标：

建设一套完整、可复现、具有正式研究规模、
可以冻结版本的全国森林生态研究数据集。

不是完成论文实验。

完成后停止扩展数据需求，
提交最终数据建设报告。