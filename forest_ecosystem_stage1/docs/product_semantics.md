# 原始产品语义与引用

本阶段保留原始数值；比例因子、单位和填充值来自产品元数据与下列说明。不得在读取时同时套用 TIFF scale 和同值的 STAC scale，造成重复缩放。

|数据|原始数值与单位|分类/质量规则|依据|
|---|---|---|---|
|D1_legacy（停用）|原生 EPSG:4326 栅格，标称 30 m；观察到 10/11/12，NoData=-128|类别对应未验证，三个映射均为 null；旧 CVP 编码不适用|[发布记录 v2](https://zenodo.org/records/15559086)；用户确认 `D1_legacy_class_mapping.yaml`|
|D1|CVP v1.0 公开 1 km 产品，Krasovsky 1940 Albers；七期 1990/1995/2000/2005/2010/2015/2020|原说明表验证 2=天然林、33=人工林；NoData=-128 为未知/未映射；每期独立仿射，不能按数组索引堆叠|[官方来源](https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a)，`D1_cvp_semantics.yaml`，许可 CC BY-NC 4.0|
|D2|温度/露点 K；降水 m；向下短波辐射 J/m²；三层土壤含水率 m³/m³|状态量为日平均，`_sum` 为累计通量。产品可能有 GRIB 压缩导致的异常通量值；保留并记录，不自动置零|[ERA5-Land 日聚合说明](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR)|
|D3|三个反射率 band 的 scale=0.0001；原始 int16|QC 的 0–1 位为 MODLAND，红/近红外/蓝质量分别为 2–5/6–9/10–13 位；State 的 0–1 位为云状态。保留所有位与观测日序，不先筛除|[MOD09A1.061](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD09A1)|
|D4|Gpp_500m 为 8 日累计 kg C/m²，scale=0.0001；Psn_QC 为 uint8|QC bit0 品质、bit1 Terra/Aqua、bit2 探测器、bits3–4 云、bits5–7 置信标志。GPP 产品已有缺失输入填补环节|[PC 产品元数据](https://planetarycomputer.microsoft.com/api/stac/v1/collections/modis-17A2HGF-061)、[质量说明](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD17A2HGF)|
|D5|林龄年，Albers 30 m，int16，实测 NoData=32767|-1 非森林，0 扰动当年；指定产品为 V2.0，对应 Figshare 历史记录版本 3。不能将 2019 年龄推广成其他年观测|[版本 3 元数据](https://api.figshare.com/v2/articles/24464170/versions/3)、[产品论文](https://essd.copernicus.org/articles/17/3219/2025/essd-17-3219-2025.html)|
|D6|LC_Type1 为 IGBP 1–17；QC 为离散类别，非 D3/D4 位规则|1–5 分别为常绿针叶、常绿阔叶、落叶针叶、落叶阔叶、混交林；6–17 为其他覆盖类。不能由这些类别判断人工林/天然林|[MCD12Q1 分类表](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD12Q1)|
|D7|高程 m，原生 1 arc-second，经纬度 WGS84；获取的是 GL1，不是 GL1 Ellipsoidal|垂直参考与空洞处理应沿产品元数据解释；本阶段未计算坡度|[OpenTopography SRTM GL1](https://portal.opentopography.org/raster?opentopoID=OTSRTM.082015.4326.1)|
|D8|Burn_Date 原始日序；0 表示未燃烧；原始特殊缺失值保留|QA bit0 陆/水、bit1 有效观测、bit2 缩短观测期、bit3 重标记、bits5–7 特殊条件；不可把所有 0 当作可靠无火|[MCD64A1](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD64A1)|
|D9|lossyear 0 或 1–25，对应无损失或 2001–2025；不在下载阶段截断|datamask 0 无数据、1 陆地、2 持久水体|[官方 v1.13 下载说明](https://storage.googleapis.com/earthenginepartners-hansen/GFC-2025-v1.13/download.html)|
|D10|sif_dc 单位 mW/m²/nm/sr，scale≈0.0001，int16 fill=-32768；观测数 n 与云量保留|2018 实际起始为 5 月；原始 ANN 检索产品身份保留，不冒称新训练或其他 SIF 产品|[源记录](https://zenodo.org/records/22766916)和实际 NetCDF 头|

D1_legacy 与 D10 发布记录标为 CC-BY-4.0。CAFA V2.0 API 的 license 字段为空；OpenTopography 页显示 Use License: Not Provided，均记录为未明确提供，不自行推定许可。PC 集合 license 字段为 proprietary，与 NASA 产品说明的使用条款分别留存；正式公开再分发时需要按来源核对，并引用 NASA 产品 DOI。本次不向 Git 提交任何原始数据。

D1_legacy 对应 ESSD 预印本页面当前标为作者撤回；已保留该来源状态，未据此引用其性能或科学结论。Zenodo 文件是否可读、校验和是否一致与论文发表状态分别记录。
