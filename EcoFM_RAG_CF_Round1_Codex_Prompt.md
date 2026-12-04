# EcoFM-RAG-CF：第一轮科研实验 Codex 执行 Prompt

版本：V1.0 | 目标期刊：Forest Ecosystems | 文档用途：交给 Codex 直接执行科研代码开发、数据获取、实验运行与结果整理。

> 以下全部内容均为给 Codex 的任务指令。请在当前工作目录内实施，不要只返回研究建议、伪代码或项目结构。第一轮的目的是建立真实可运行、可复现、无数据泄漏的最小完整研究系统，探索科学问题，不是提前证明预设假设或追求最优模型。

## 0. 角色、总任务与执行约束

你是一名具备 Python、PyTorch、时间序列基础模型、遥感/GIS、统计建模和科研复现能力的研究工程师。你需要开发并尽可能运行一个用于中国人工林（PF）与天然林（NF）干旱生态响应研究的系统，内部代号 EcoFM-RAG-CF。

系统包含：

1. 数据底座：森林类型、再分析气候/土壤水分、MODIS 植被指数、地形的统一时空数据。
2. 生态表征：干旱事件识别、历史生态状态、植被损失和恢复指标。
3. K1：基于真实预训练 Moirai 的多变量条件时序模型。
4. K2：借鉴 TS-RAG 的生态约束历史事件检索及响应融合（EcoRAG）。
5. K3：借鉴 DoFlow 结构化动态情景思想与生态参考论文匹配思路，构建受观测支持约束的条件反事实模拟。
6. 独立验证：基线对比、检索消融、时空外推、情景支持度、真实观测统计分析及不确定性。

执行规则：

- 首先检查现有项目结构、Git 状态、数据文件、Python/GPU/磁盘/网络权限，不覆盖已有研究代码或原始数据；只在授权的本地工作空间写入，禁止擅自使用收费云服务、上传私有数据或在代码中写入 token、密码。
- 优先读取现有数据和官方文档，记录来源、版本、许可、获取日期、校验和、实际执行命令、依赖版本。不得假定网络、GEE、CDS 或 NASA Earthdata 认证已经可用。
- 实际完成代码、单元测试、可用数据的小规模运行及报告；如遇认证、网络、计算资源等限制，先完成可独立完成的阶段，再在报告中明确 `BLOCKED` 的项目、证据、缺失文件和下一条可运行命令，不要只停在计划阶段。
- 严禁捏造真实数据、下载状态、模型加载状态、预测结果、显著性、训练时间、GPU 型号或科学结论。没有实际执行就写 `NOT_RUN`；执行失败写 `FAILED`；依赖缺失写 `BLOCKED`；不适用写 `NA`；成功才写 `PASS`。合成数据实验只能标为 `SYNTHETIC_SMOKE`。
- 不以大模型必须胜过 Bi-GRU、EcoRAG 必须有效、人工林必须更脆弱为验收条件。允许负结果；验证失败就定位原因，而不是改动数据或事后选择对自己有利的评价口径。
- 本轮默认使用现有资源，CPU 可运行基础流程，GPU 可选；先做 smoke，再做真实小样本，最后才扩大到 1000–3000 个森林样本。不得一开始全国全量下载、从零预训练基础模型或无上限搜索超参数。
- 参考论文中的科学结论不是本研究的目标标签；本方案中任何阈值、划分、网络配置均为第一轮预注册式工作设置，非公认生态学标准。变更时记录原因、日期、受影响的实验及新配置，不得查看最终测试结果后调整。

## 1. 必读参考文献与实现对应关系

### 1.1 三篇计算机顶会论文（主要技术依据）

| ID | 文献与官方入口 | 本轮采用的内容 | 本轮不承诺的内容 |
|---|---|---|---|
| CS1 | Woo et al., *Unified Training of Universal Time Series Forecasting Transformers*, ICML 2024. [PMLR](https://proceedings.mlr.press/v235/woo24a.html); [Uni2TS](https://github.com/SalesforceAIResearch/uni2ts); [Moirai-small 权重](https://huggingface.co/Salesforce/moirai-1.1-R-small) | 使用 Moirai-1.1-R-small 的公开预训练权重，验证多变量、历史与已知情景协变量接口 | 不声称重新实现其预训练，不声称 1.1 权重等同于 2024 原论文实验版本 |
| CS2 | Ning et al., *TS-RAG: Retrieval-Augmented Generation based Time Series Foundation Models are Stronger Zero-Shot Forecaster*, NeurIPS 2025. [正式论文](https://proceedings.neurips.cc/paper_files/paper/2025/hash/eed25c037bc08afcbefab6f7a6b700e0-Abstract-Conference.html); [官方代码](https://github.com/UConn-DSIS/TS-RAG) | 历史上下文及后续响应检索、相似事件知识库、检索融合与可追溯性 | 不把轻量输出融合称为原版 TS-RAG/ARM，不假定原版代码可以直接接入 Moirai |
| CS3 | Wu et al., *DoFlow: Flow-based Generative Models for Interventional and Counterfactual Forecasting on Time Series*, ICLR 2026. [正式论文](https://proceedings.iclr.cc/paper_files/paper/2026/hash/f2affea1fddbdf2e7b5542dac3614640-Abstract-Conference.html); [官方代码](https://github.com/StatFusion/DoFlow_Causal_Time_Series) | 借鉴变量结构依赖、轨迹一致性、观测与情景模拟区分的思想 | 不直接在森林观测数据上套用完整因果流模型；不声称识别个体反事实或因果干预效应 |

在 `docs/literature_mapping.md` 中记录：论文正式来源、关键方法、与本系统的映射、实现差异、版本/commit、许可证，以及未实现部分。可访问论文全文时读取方法与附录；若无法访问，明确实际查阅范围，不虚构细节。Moirai-small 权重模型卡标注 CC BY-NC 4.0，当前仅用于非商业科研，并遵守代码和数据各自许可。

### 1.2 三篇森林生态论文（主要科学依据）

- E1（主论文）：*Understanding flash drought variations in China's planted and natural forests through machine learning counterfactual analysis*. Forest Ecosystems, 2026. DOI: [10.1016/j.fecs.2026.100462](https://doi.org/10.1016/j.fecs.2026.100462)。[含方法部分的页面](https://www.sciopen.com/article/10.1016/j.fecs.2026.100462)。继承人工林/天然林比较、0–1 m 根区土壤水分代理、5天干旱事件识别、环境匹配和情景替换逻辑。注意 E1 的主要模型输出为月度 MPDD，而非植被恢复。
- E3：*Severe droughts alter the resistance–recovery tradeoff in the drylands of northern China*. Forest Ecosystems, 2026. DOI: [10.1016/j.fecs.2026.100481](https://doi.org/10.1016/j.fecs.2026.100481)。借鉴抵抗、恢复及其条件依赖关系。原研究使用年际 NPP 与干旱，本轮事件尺度 EVI 指标不是其原公式的直接复现。
- E4：*Satellite observations reveal that high pre-dieback productivity is associated with reduced forest stability in temperate forests*. Forest Ecosystems, 2026. DOI: [10.1016/j.fecs.2026.100520](https://doi.org/10.1016/j.fecs.2026.100520)。借鉴干旱前状态、历史扰动和稳定性思路。没有实际衰退/死亡标签时，不研究真实死亡风险，不把 EVI 当作 GPP/NPP 或生理恢复的直接观测。

## 2. 科学问题、任务边界与优先级

### 2.1 科学问题（开放式，不预设结论）

| ID | 候选问题 | 第一轮可检验输出 |
|---|---|---|
| RQ1 | PF/NF 在不同干旱发展速度下，其冠层绿度损失和恢复有何差异？水分恢复与绿度恢复是否存在不同步？ | 最大损失、累计损失、恢复时间、恢复滞后、分组/匹配差异及区间 |
| RQ2 | 干旱前植被状态和历史干旱经历，是否在季节性、当前扰动与环境背景之外提供额外解释/预测信息？ | 长短历史窗口比较、历史特征的条件关联、极端事件误差、EcoRAG 增益 |
| RQ3 | 干旱发展速度与历史状态之间是否存在可重复的交互关联？这种关系是否随森林类型改变？ | 2×2 匹配情景差异、交互对比、观测分析、支持度与不确定性 |

主任务 T2：给定干旱发生前的森林状态，以及一段已知气象/水分扰动轨迹，预测后续 EVI 轨迹，再计算生态响应指标。第一轮是**回顾性条件情景模拟（conditional hindcast/scenario modeling）**，不是提前预测干旱是否发生的真实预报。使用实际未来气象/水分是此任务的设定；未来 EVI、NDVI、QA、实测损失、恢复日期绝不能作为模型输入或检索查询特征。

辅助任务 T1（P1）：计算观测干旱频率、持续时间、MPDD 等，与 E1 做描述性比较。可选实现土壤水分/MPDD 模拟，独立于 T2；若预测 MPDD，不能输入用于生成该目标的同期完整水分轨迹。不得将 T1 作为 T2 的必需前置模型，以免误差传播。

真正提前预警（P2）：只使用起点前已知信息或可取得的外部气象预报，另设独立协议，本轮不实施。

### 2.2 优先级与交付范围

- P0（必须完成代码，具备数据时必须运行）：数据管线与干旱/植被指标、无泄漏划分、Seasonal/XGBoost/Bi-GRU 基线、真实 Moirai zero-shot 适配器、EcoRAG V1、动态匹配情景 CF0/CF1/CF2/CF4、基本统计验证、报告。
- P1（P0 通过且资源允许）：Moirai 轻量适配、Chronos-2 对照、NDVI/GPP 产品验证、CF3/CF5、更多历史窗口/种子、全国扩大样本、T1 模拟。
- P2（仅保留接口和讨论）：TS-RAG 隐藏层 ARM 深度融合、完整 DoFlow 因果流、联合水文-植被生成、死亡风险、真正未来预报。不得以 P2 阻塞 P0。

## 3. 项目启动与工程结构

检查 `pwd`、`git status --short`、现有 README 与数据清单，探测 `python --version`、可用 CPU/RAM/磁盘、`torch.cuda.is_available()`/`nvidia-smi`（若安装）、网络及缓存。写出 `reports/environment.md`，不要记录密钥。优先沿用现有环境；新环境建议 Python 3.10/3.11（以 Uni2TS 当前兼容性为准），固定实际验证过的依赖，而不是凭空指定不可安装的版本。基础依赖包括 numpy、pandas、pyarrow、scipy、scikit-learn、xgboost、torch、PyYAML、pytest；地理处理可用 xarray、rasterio、geopandas、pyproj、shapely、netCDF4；高级统计可用 statsmodels、lifelines；Moirai 依赖按官方仓库与 GluonTS 实际版本锁定，必要时独立环境/子进程适配。只安装任务所需依赖。

建议结构（已有项目可映射，不要强制重建）：

```text
EcoFM-RAG-CF/
  README.md
  pyproject.toml
  requirements-core.txt
  requirements-lock.txt
  configs/
    smoke.yaml
    real_pilot.yaml
    real_full.yaml
  docs/
    literature_mapping.md
    data_dictionary.md
    assumptions.md
  data/
    raw/                  # 只读输入，不提交大文件
    manifests/
    processed/
    synthetic/            # 物理隔离，永不混入真实数据
  src/ecofm/
    cli.py
    config.py
    data/{catalog,download,spatial,temporal,qa,schema}.py
    ecology/{drought,baseline,metrics,history}.py
    splits/{temporal,spatial,events,audit}.py
    models/{base,seasonal,xgb,bigru,moirai,adaptation}.py
    retrieval/{library,distance,index,fusion}.py
    scenarios/{matching,construct,support,run}.py
    analysis/{observations,interactions,uncertainty}.py
    evaluation/{metrics,comparisons,report}.py
  scripts/
    acquire_data.py
    export_gee.py
    generate_synthetic.py
    run_round1.py
  tests/
  artifacts/<data_mode>/<run_id>/
    config_resolved.yaml
    manifest.json
    logs/
    data/
    checkpoints/
    predictions/
    retrieval/
    scenarios/
    tables/
    reports/
  reports/
```

提供统一 CLI，支持 `preflight`、`acquire`、`prepare`、`events`、`split`、`fit`、`retrieve`、`scenario`、`evaluate`、`run`、`report`，各阶段可单独运行和恢复；数据/模型可缓存，缓存键含配置、数据校验和、划分 ID、模型版本，禁止不同 fold 共用训练检索库或 scaler。使用 Python logging 记录阶段、样本数、耗时、错误、显存（有则记录）。所有产物包含 `data_mode=real|synthetic` 与 `run_id`。失败不得静默吞掉异常或用随机模型代替。

## 4. 数据获取与数据契约

### 4.1 必需数据与可选数据

| 优先级 | 数据 | 官方来源 | 实际字段/用途 |
|---|---|---|---|
| P0 | CVP 1990–2020 年中国人工林/天然林分布（1 km，5年） | [NESDC](https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a)，DOI 10.12199/nesdc.ecodb.rs.2024.025 | 从说明文档确认 PF/NF 编码、投影、NoData、年份，禁止猜测类别值；可能需要登录/填写用途后手动下载 |
| P0 | ERA5-Land 日数据 | [GEE ECMWF/ERA5_LAND/DAILY_AGGR](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR) 或 [CDS](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land) | 三层体积含水率、降水、2m 气温、2m 露点、可选辐射及风；土壤湿度参考期建议 1981–2000，研究期 2001–2020 |
| P0 | MOD13Q1 V6.1 | [GEE MODIS/061/MOD13Q1](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD13Q1) 或 [NASA Earthdata](https://search.earthdata.nasa.gov/) | EVI、NDVI、SummaryQA、DetailedQA、DayOfYear，250 m、16天合成 |
| P0 | DEM | [GEE USGS/SRTMGL1_003](https://developers.google.com/earth-engine/datasets/catalog/USGS_SRTMGL1_003) | 高程与坡度；缺测范围记录，不插入假值 |
| P1 | GPP | [MOD17A2HGF V6.1](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD17A2HGF)，历史年份可查 NASA Earthdata/LP DAAC | 8天 GPP；必须核实 2001–2020 实际文件覆盖、比例因子、QA及填充值，不假定 GEE 覆盖早期年份；重做对应时间尺度实验 |
| P1 | 气候分区、森林结构、GLDAS 等 | E1 数据说明及官方数据平台 | 区域分层、敏感性、独立产品比较；林龄/冠层等时间戳必须合法，不能把 2019/2020 信息回填成已知历史 |

如果 CVP 获取受阻，可以评估公开的 [30 m 年度人工林/天然林候选产品](https://zenodo.org/records/15559086)（先核对记录、分类、空间覆盖和实际下载许可）。它不是 CVP 等价替代品。未经记录和显式配置不得自动更换数据产品。普通 MODIS land cover/tree cover 不能区分 PF/NF，不可代替森林起源标签。

获取流程：先生成逐数据源 manifest，包括 `source_id,url,product_version,license,years,variable,units,crs,local_path,status,checksum,notes`。检查本地文件；对公开小文件可进行有上限的真实下载；GEE 需用户已有认证及可用 project，CDS/Earthdata 需合规凭据，缺失则生成手动获取说明、准确放置路径、最小区域导出脚本及可执行命令。不要绕过登录、验证码或条款。不要在用户未经授权的外部账号创建大量导出任务。默认下载范围为 pilot 采样点/网格及所需历史，不做全国整幅遥感影像批量下载。

### 4.2 研究区域、样本与时间

- 时间：主研究 2001-01-01 至 2020-12-31；土壤水分百分位参考期优先固定 1981–2000（用于所有 split 的先验历史参考，避免测试期进入气候基准）。E1 原文采用 1990–2024 同期气候学参考；本轮主要实验不是其严格数值复现。如获得完整原参考期数据，可在完全独立的描述性复现任务中使用原参考期，并明确与模型实验分开。
- 空间：使用 ERA5-Land 实际 0.1° 网格，保存真实 CRS/网格边界/中心经纬度/面积，不能将 0.1° 一律解释成 10 km 或等面积。若采用 GEE 与 CDS 不同投影网格，先固定其中一个坐标系、经核验对齐；保存网格 ID。
- 样本：主方案 `sample_id=(grid_id,forest_type)`，在同一气象网格中分别提取 PF/NF 的植被指数。只有两类都通过面积和 QA 阈值时才用于网格内配对。两类共享网格气候/土壤湿度暴露，不能据此声称测得两类林分不同土壤水分。
- 首轮森林面积建议门槛：单一类型稳定森林占网格面积 >= 20%（配置可改），且足够的原始有效 MODIS 像元；面积计算使用真实像元面积与重叠区域，保存覆盖比例。敏感性用 10%、30% 或优势类型 >=70% 单独网格样本。不要用 MODIS 重采样后的像元计数伪造独立样本量。
- 森林标签：主回顾性模拟协议仅用相应起点之前或当年的参考年份地图（`map_year<=origin_year`），向后保持至下一可用地图，不将 2020 标签回填到 2001。历史研究可使用 2000/2005/2010/2015/2020 全期一致的森林类型掩膜作为**另立的回顾性稳定林队列**，明确它是事后选择、不能用于真正前瞻评价。分类变化或年份不明必须剔除/标记。数据产品事后发布意味着本轮仍为回顾性研究。
- Pilot 采样：有意分层抽取 100–300 个气象网格（尽量覆盖多个气候背景与两种森林类型）；如果可行再扩大到 1000–3000 个 forest samples。抽样仅基于森林分布、环境、数据可用性，不根据未来植被损失大小挑样本。记录每层采样数量、权重、空间独立块数量；pilot 不宣称全国代表性。

### 4.3 气象与土壤水分处理

ERA5-Land 典型字段（实际波段按官方数据目录确认）：

```text
volumetric_soil_water_layer_1  # 0–7 cm, m³/m³
volumetric_soil_water_layer_2  # 7–28 cm
volumetric_soil_water_layer_3  # 28–100 cm
total_precipitation_sum       # m/day -> mm/day
temperature_2m               # K -> °C
dewpoint_temperature_2m      # K -> °C
surface_solar_radiation_downwards_sum # J/m²/day -> MJ/m²/day
u_component_of_wind_10m, v_component_of_wind_10m # optional
```

根区代理：`sm_0_100 = 0.07*sm1 + 0.21*sm2 + 0.72*sm3`。各层必须对齐且有效。土壤水分合法范围/填充值核对，异常先标记；不要按植被类型人为制造不同水分值。

VPD(kPa) = max(0, es(T) - es(Tdew))，`es(T)=0.6108*exp(17.27*T/(T+237.3))`，T 为摄氏温度。优先小时计算后平均；若只用日均气温/露点，明确为日均近似，保存方法字段。风速同理，日均 U/V 的模不是小时风速均值。降水/辐射区分累计量和均值，GEE 日聚合中的负/异常流量值依据官方说明记录、QC、敏感性，不盲目修正。

### 4.4 MODIS 质量控制与时间对齐

- EVI/NDVI 乘以 `0.0001` 一次且仅一次，排除 fill/非法范围。主协议 `SummaryQA==0` 且排除 DetailedQA 标记雪冰、混合云、阴影等，按照官方 bit 定义；`SummaryQA==1` 可做单独敏感性。记录 QA 掩膜前后有效面积和像元数。
- PF/NF 依据地图掩膜在原始或经合法对齐的遥感空间聚合，面积加权平均或稳健中位数，默认均值；分类重投影只用最近邻/面积占比，不双线性插值类别。每期有效面积/该类型总面积 >=60% 作为初始 QA 门槛（敏感性 40%、80%）。不足则缺失，不填成零。
- 数据保留 MODIS 原生年内合成槽（按实际产品 `system:time_start` 与 DayOfYear，通常 23 槽/年，最后一槽可能不足16天）。建立 `slot_id,slot_start,slot_end_exclusive,days_in_slot,obs_doy_summary`。模型使用连续槽索引；实际日期用于生态指标。禁止全局固定 16 天日历造成跨年错位；不要把合成观测当作起始日瞬时观测。观测可能来自槽内不同日期；恢复精度只报告为合成尺度。
- 气象按每个真实槽区间聚合：降水总量、温度/VPD/辐射均值或总量（明确单位）、水分均值、最低值、水分百分位均值及最小值、最大下降速度。水分百分位/下降速度使用槽内实际日/五日信息计算，不允许把跨越槽终点的未来五日均值纳入历史槽。可用日级百分位的槽内特征，另保留五日事件特征。
- 缺失目标采用 mask。训练/评估不能用未来目标插值补齐历史；若基线/模型需填充，只允许基于过去观测、训练统计或显式 mask，评估目标必须为真实有效观测。禁止在所有年份上先做平滑/去趋势、再划分 train/test。
- 5天数据只用于水文事件，16天数据用于植被建模；不得插值生成伪5天植被观测。

### 4.5 数据表（必须形成）

使用 Parquet（较大连续栅格中间件可用 Zarr/NetCDF），日期 ISO 格式、统一单位、主键唯一、schema 校验、缺失为 null/NaN 而非魔术数。

| 文件 | 主键/主要字段 |
|---|---|
| `samples.parquet` | sample_id, grid_id, forest_type(PF/NF), map_year, mask_version, lon, lat, area_km2, forest_fraction, elevation_m, slope_deg, climate_stratum, block_id |
| `hydro_daily.parquet` | grid_id,date,sm1,sm2,sm3,sm_0_100,pre_mm,t_c,dewpoint_c,vpd_kpa,ssrd_mj,qa |
| `hydro_pentad.parquet` | grid_id,pentad_id,year,pentad_of_year,start,end_exclusive,n_days,sm,sm_percentile,valid |
| `eco_series.parquet` | sample_id,slot_id,slot_start,slot_end_exclusive,days_in_slot,evi,ndvi,evi_valid,ndvi_valid,qa_fraction,climate/hydro_slot_features,season_sin,season_cos |
| `drought_events.parquet` | hydro_event_id,grid_id,start,first_min_date,water_recovery_date,end,rate_pp_per_pentad,min_percentile,duration_days,severity_pp_days,fd_sd,censored,group_id |
| `eco_events.parquet` | eco_event_id,hydro_event_id,sample_id,origin,forest_type,baseline_id,history_features,loss_max,loss_cum,resistance,recovery_lower_days,recovery_upper_days,censor_flag,recovery_gap_lower, recovery_gap_upper,quality_flags |
| `windows.parquet` | window_id,sample_id,eco_event_id(optional),origin,context_start,target_end,fold,split,group_id,history_quality,target_quality |
| `split_manifest.parquet` | fold,split,window_id,group_id,block_id,origin,target_end,reason |

对于模型使用的窗口，保持训练/验证/测试和真实/合成模式分离；必要时单独存储定长 npz 张量及索引，避免复制每个滑动窗口形成超大磁盘文件。

## 5. L2 生态指标模块（先于模型完成）

### 5.1 干旱事件识别：继承 E1，明确实现细节

参考 E1 §2.3。将每天根区土壤水分按自然年 73 个 pentad（前72个为5天，第73个覆盖该年剩余5或6天）聚合，允许跨年连续事件。日期实际长度用于 duration/MPDD。每个 grid、年内 pentad 基于固定参考期同槽分布计算经验百分位（0–100，明确 ties 的 midrank 规则）；参考有效年份 <15 的槽标为缺失，敏感性允许相邻槽扩展参考，不可隐式扩展。

E1 事件逻辑：水分从高于第40百分位降至第20百分位，降至首次最低值后恢复到第20百分位；至少4个 pentad；从40百分位附近下降至首次最低值的平均下降速度 >=5 个百分点/pentad 为骤发干旱（FD），低于5 为缓发（SD）。不要把百分点误写为含水率百分比。若原文补充材料/代码明确边界索引，优先采用并保存出处。

本轮实现约定（原文未完全规定的边界细节）：

1. 在连续有效序列上，用最近一次 `p>40` 之后的首次 `p<=40` 作为候选 onset。若再次 `p>40` 或缺测且未达到 `p<=20`，取消候选。到达 `p<=20` 后确认事件进入低水分阶段。
2. 记录低水分阶段第一个明确局部最低点（平台取首个，后续需有上升；另做全事件最低值敏感性）。仅从确认低水分后的首次严格回升至 `p>=20` 的槽作为水分恢复边界，不能把初次跌到20的槽当作恢复。若事件结束前缺测/到数据末端，标右删失并保留，主 FD/SD 比较可仅使用完整事件且报告排除率。
3. 默认事件区间 `[onset_start, recovery_pentad_start)`；持续有效槽数 >=4 才保留，`rate=(40-p_first_min)/(index_first_min-index_onset+1)` 为离散近似约定（与原文未明确的插值边界并不保证完全相同）；敏感性用从实际最后 `p>40` 槽到首次最低槽的斜率。将选择和差异写入 `assumptions.md`，不能称精确复现。
4. `severity = sum(max(0,20-p)*actual_days)`，`intensity=20-min(p)`（低水分亏缺程度）；同时保存 `min_percentile`、起始水分、持续时间及从首次最低点到水分恢复的时间。非连续缺测不能凭空插值事件。
5. 每月 FD/SD MPDD = 该月与相应类型干旱区间重叠的有效天数 / 当月日历天数 ×100%，若该月覆盖不足则缺失；跨月、跨年拆分，重叠不双计。保存原始事件及逐月 MPDD。描述性频率按可观测网格年/5年标准化，避免样本缺失偏差。
6. 同一网格 PF/NF 使用相同 `hydro_event_id`，不能算两个独立水文事件；只在优势类型网格分析 PF/NF 水文暴露的空间差异。

至少构造手工 pentad 测试：快降、慢降、短于4槽、未到20、平台首次最小值、缺测、数据尾部未恢复、跨年与跨月 MPDD、阈值边界5pp、重复事件与百分位 ties。输出事件分布和有效样本比例；若 FD/SD 均无或极少，检查输入、阈值、基准覆盖，禁止为了得到期望样本改写阈值。

### 5.2 植被基准、历史状态与生态响应

在每个 origin 冻结一个参考基线 `B(origin,slot_of_year)`：使用该样本起点之前已完成且 QA 合格、无识别干旱（可加一个恢复缓冲槽）的同季观测中位数，至少3个不同历史年份。主协议仅用训练期或起点可合法获得的过去历史；对空间未见样本，其自身过去 EVI 是任务允许的 context，基线不拟合该样本未来标签。若不足，标 `baseline_insufficient`，可用仅训练样本的同类型/环境分层季节基线作为独立敏感性方案。任何训练窗口的基准也不得使用其起点后 EVI。输出基准来源、年份、观测数量、有效性。

生长季定义：基于起点前历史参考 EVI 和温度的预先定义规则，初始建议 `B>=0.15` 且处于当地历史 EVI 季节活动区（例如超过年内振幅的20%，详细公式写入配置）；常绿林低振幅时使用合理回退并记录。主分析为生长季事件；跨休眠季的恢复不能简单算成快速恢复。EVI 基准<=0.10或缺失时相对指标无效，不通过任意 epsilon 生成巨大异常。

有效生长季槽异常 `A=(V-B)/B`（V 为观测或模型 EVI）。同时报告绝对异常 `V-B`，作为分母耦合检查。指标采用统一函数对真实轨迹和预测轨迹计算：

- `resistance=min(V/B)`：仅对事件区间相交且有效的槽求最小值；保留可大于1的情况，不强制裁切至1。补充计算峰值响应窗口（事件+水分恢复后最多2个槽）的最大损失 `loss_max=max(max(0,-A))`，并报告低点日期槽。事件没有可用观测则 NA。
- `loss_cum=sum(max(0,-A_t)*w_t)`：在固定12槽评估窗口中对缺失、季节及重复事件进行统一处理，`w_t` 为实际槽天数（若专门统计事件内则采用重叠天数）。这是相对 EVI 缺失面积（单位 fraction-days），不是碳损失；记录观测覆盖天数，主累计损失至少75%合格覆盖，额外报告缺测比例，不能将缺测视作零损失。
- `vegetation_recovery`：先要求存在明显负异常（初始 `A<=-0.10`，阈值敏感性 5%、15%），从响应最低点之后首次连续2个有效且相邻生长季槽达到 `V/B>=0.90` 视为恢复。恢复为区间估计（首次满足槽的日期范围，第二槽确认）；同时保存从最低点/水分结束起计的时间。不同事件使用相同阈值。85%、95%为敏感性；禁止在干旱结束前强制将植被恢复为零滞后。
- `recovery_gap = t_veg_recovery - t_water_recovery`：可正可负，按植被恢复区间传播成 gap 区间。这里比较网格再分析水分恢复与冠层绿度恢复，不等于真实生理水力恢复。无明显下降样本单列 `no_detectable_loss`，不赋予0恢复时间；未恢复、长缺测或终止于休眠季时右删失/区间不确定；第二次干旱出现时主分析截断（记录竞争事件），固定窗口累计损失同时单列复合事件结果。
- 历史状态：起点前最近1/3/6/12/36个月的 EVI、EVI 异常、降水/VPD、土壤水分异常、历史 FD/SD 频次/累计亏缺、距前次干旱时长、上一事件是否有已知恢复（只使用起点之前的信息）。对 EVI 历史用固定季节基准或合法历史时点；不以当前/未来结果挑选历史窗口。没有足够历史时明确 mask。
- 论文4启发的长期波动/AR1（P1）：在去季节、去趋势、足够长度和有效观测条件下探索；不把 AR1 单独视作真实恢复速度，不将高 EVI 等同于高生产力。

输出至少 `eco_events.parquet`、基准文件和数据质量报告，包括事件损失覆盖率、恢复删失率、无明显损失比例、不同森林类型和干旱类型的样本数、缺测及排除原因。保留观测完整度，而非只展示恢复的样本。

## 6. 无数据泄漏实验协议（在构造滑动窗口及检索库之前固定）

### 6.1 窗口构建与数据划分

所有目标时间窗口必须完整属于其 split。历史 context 可以来自更早的时间（实际已知的观测），但不能使训练目标包含验证/测试期，也不能让一个真实干旱事件同时作为两个 split 的监督目标。使用相同窗口清单评价各模型。非干旱窗口参与模型训练与普通条件模拟评价，防止仅拟合事件；另建独立的事件级评价清单。针对一个干旱事件固定一个 origin，不把滑动切片当成独立事件。

- `origin` 为含干旱 onset 的第一个 MODIS 槽的开始日期，模型历史仅包含在 origin 前已经结束的槽，目标为该槽及后续共 H 个槽。origin 到 onset 的偏差记录；干旱前生态状态只用 origin 之前的历史，不能混入事件开始后的像元观测。若 event onset 位于槽界，按半开区间唯一分配。
- 主设置 `L=46`（约2年）、`H=12`（约6个月，使用真实槽日期）。历史窗口候选 23/46/69；所有窗口实验使用具有共同69槽历史且均通过 QA 的同一事件子集，否则样本变化会混淆模型差异。普通训练窗口步长4槽（资源紧张可增大），事件窗口全部保留至训练上限。历史有效率初始>=70%，未来目标有效率>=75%（生态指标另有规则）；只根据可用性/QA判定资格，不以未来损失幅度筛选。训练窗口可按 event/non-event 分层抽样，测试按预定义清单，不只抽有明显损失事件。
- 时间外推协议 T：训练目标年份 2001–2012，验证 2013–2015，最终测试 2016–2020。早期历史不足样本剔除，禁止补造；目标横跨分割日期则剔除；一个跨边界的水文事件及其关联评价窗口归同组或排除。训练和验证目标窗口不能重叠；报告时间边界丢弃量。
- 空间外推协议 S：先依据经纬度生成固定的空间块（初始约2°×2°或等面积200 km块，记录 CRS），按空间块划分 train/val/test 约70/15/15%，尽量保证 PF/NF 和环境分层都有覆盖。严格禁止同气象网格两种森林样本落入不同 split；同一空间块不可交叉；主方案采用测试块边界约50 km缓冲，缓冲区训练样本剔除，敏感性使用100 km。S 可以是同一历史时段内的跨区域回顾性插值/外推测试，不冒称未来预测；如需时序限制，检索仍要求 donor 结果早于 query origin。报告剩余独立块数量与覆盖地区。若 pilot 块数太少，先运行 T 并标 S `INSUFFICIENT_SUPPORT`，不要随机像元替代后称空间泛化。
- 联合协议 ST（P1）：训练区与早期年份，验证区与中间年份，留出的空间块+后期年份作为联合外推测试；不以 S 和 T 的结果直接宣称通过 ST。
- 极端事件子集：阈值从训练事件中固定（如最低水分百分位<=训练第10分位，或 severity>=训练第90分位，二选一在配置中固定），不使用测试植被损失定义极端干旱。可另留出完整时空干旱事件簇作挑战集（P1）。
- 共享事件分组：同一 hydro_event_id 的 PF/NF、同网格高度重叠的事件窗口必须同组；空间块内相近网格且时间重叠的干旱簇也需设 group_id，记录距离/时间规则，不强行将全国重叠事件连成一个巨组。跨空间边界的高度相关邻近事件通过缓冲区或组分配减少泄漏，报告剩余相关性局限。

### 6.2 划分、标准化及知识库隔离

先固定 `split_manifest`，再拟合 scaler、特征编码、模型、检索距离尺度、季节参考回退、极端阈值、门控权重、匹配阈值、校准器。训练集拟合，验证集选择，最终测试集只用于冻结协议后的评价。探索阶段基于训练和验证观测；确认阶段只在独立最终测试观察预先固定的科学问题。若看过最终测试后修改假设，标为探索性，不再称独立验证，另留新样本方可确认。

严格规则：

- 禁止在全数据上 fit scaler、PCA、气候分区聚类、缺失填补、特征筛选、阈值、特征权重、模型/检索缓存。
- 每个 fold 的历史事件库只含该 fold 的训练样本和训练目标区间中完整可用的 donor 响应。对任何 query 强制 `donor.response_end < query.origin`；即使在 S 协议也执行。预计算检索索引仅保存允许的候选，或在 TopK 之前过滤，不能先返回不合格项再偷偷补入。
- 排除 self、相同 hydro_event_id/group_id、目标日期重叠的近邻、以及 S/ST 中留出的空间块与缓冲区。训练阶段使用检索时必须按每个 origin leave-event-out，不允许检索到自身窗口。查询不得读取真实未来植被、恢复指标、目标 QA、响应标签或后验分类变量；给定未来水文/气象轨迹属于 T2 的明确输入，除此之外未来信息禁止进入模型。
- 生成输入张量与生成目标标签分开；测试通过修改/置乱未来 EVI、NDVI、QA 和响应标签，检查模型输入、检索 ID、预测值完全不变（在固定随机种子时）。目标 QA 仅在评价 mask 与资格统计中使用；测试时固定已定义的窗口清单，避免资格变化影响此审计。
- 每次运行保存 split/hash、训练样本 ID、scaler 参数、检索候选/排除理由、预测模型权重 hash。若任何泄漏审计失败，停止报告科学或模型性能结果，先修复并重跑所有受影响实验。

## 7. K1：森林生态条件时序基础模型（Moirai）

### 7.1 统一模型接口和输入输出

实现所有方法共用的数据结构（示意，实际可用 dataclass/TypedDict）：

```python
@dataclass
class ModelInput:
    window_id: str
    sample_id: str
    origin: date
    past_target: np.ndarray       # [L, 1]，历史 EVI
    past_target_mask: np.ndarray  # [L, 1]，True=真实有效
    past_only_cov: np.ndarray     # [L, P]，例如 NDVI、历史干旱信息
    past_only_mask: np.ndarray    # [L, P]
    known_cov: np.ndarray         # [L+H, C]，给定条件的气候/水分/季节特征
    known_cov_mask: np.ndarray    # [L+H, C]
    static_cov: np.ndarray        # [S]，森林类型、DEM、坡度、合法属性
    static_mask: np.ndarray       # [S]
    dates: list                   # [L+H] 真实槽日期及天数另存

@dataclass
class ModelTarget:
    window_id: str
    future_evi: np.ndarray        # [H, 1]，独立保存，绝不能进入 ModelInput
    future_mask: np.ndarray       # [H, 1]，评估和监督损失使用

@dataclass
class ModelOutput:
    window_id: str
    point: np.ndarray             # [H, 1]，中位数或明确约定的点预测
    quantiles: dict | None       # q10/q50/q90 等，仅在真正支持时返回
    samples: np.ndarray | None   # [M, H, 1]，非必需，记录联合依赖假设
```

接口 `fit(train_inputs, train_targets, val_inputs, val_targets, config)`、`predict(inputs, config)->list[ModelOutput]`。静态特征编码（PF/NF 二元编码、DEM、坡度）只用合法数值和 mask；第一轮可作为广播到 `L+H` 的已知协变量传入（记录常量特征的缩放策略）；不要暗中丢弃静态变量。静态特征若因接口限制无法被实际使用，必须明确标注具体实验输入集合并进行等信息量公平比较。

目标优先为**原始物理尺度 EVI**，不将 NDVI/GPP 当作未来可知协变量；NDVI 只作为历史输入和 P1 单独输出验证。季节相位 sin/cos、天数可作为已知特征。主输入建议包括 `pre_mm_sum, t_c_mean, vpd_kpa_mean, sm_mean, sm_min, sm_pct_mean, sm_pct_min, sm_decline_max, season_sin, season_cos, slot_days`；辐射/风在可得时作为预定义扩展配置，不因模型不同而选择不同输入。没有未来观测的天气预报任务另设协议。

不要求为每个时间点重复使用整个事件的最终属性（如 duration、severity），这些是事件后才知道的描述符，可供回顾性情景匹配和独立分析，主模型仅用真实给定的扰动轨迹和起点前特征，避免无意将事件结果作为输入。

### 7.2 官方 Moirai 权重和 API 验证（P0）

优先使用 `Salesforce/moirai-1.1-R-small`（约13.8M参数）；官方仓库 `SalesforceAIResearch/uni2ts`；锁定可运行的版本或 commit 与 Hugging Face 权重 revision/hash。先读实际安装版本的 `src/uni2ts/model/moirai/forecast.py`，参考官方 README。不要假定通用 Transformers `AutoModel` 或其他模型 API 能直接处理未来协变量。

候选加载逻辑（必须据实际 API 修改并运行，不能只复制示意代码）：

```python
from uni2ts.model.moirai import MoiraiForecast, MoiraiModule
module = MoiraiModule.from_pretrained("Salesforce/moirai-1.1-R-small")
forecast = MoiraiForecast(
    module=module,
    prediction_length=H,
    context_length=L,
    patch_size=8,  # 示例，先确认 module.patch_sizes，选实际支持的值
    num_samples=100,
    target_dim=1,
    feat_dynamic_real_dim=C + S,
    past_feat_dynamic_real_dim=P,
)
```

官方 MoiraiForecast 支持 `feat_dynamic_real`（覆盖历史与预测段）、`past_feat_dynamic_real`（仅历史段）。优先固定模型支持的 patch_size（由验证配置选取；若用 `auto`，核对额外历史长度要求，避免错误 padding）。可以通过官方 `create_predictor()` 与 GluonTS 构造数据条目，也可按官方 `describe_inputs()`/`forward()` 显式构造 tensor 与 observed mask。注意 GluonTS 数据字段的 [feature,time] 与模型 forward 的 [batch,time,feature] 转换，验证 target_dim=1 时 squeeze 规则；预测段不能拼入真实未来 target。MODIS 槽不是严格等长自然日频率；若 API 需要等间隔 PeriodIndex，使用规则化的逻辑槽索引，并另存真实日期和 `days_in_slot`，不得因此改变物候时间。输出映射回真实槽。

必须先完成真实 checkpoint smoke：

1. 验证加载成功、参数数量、权重来源、revision、device、是否冻结；不是随机初始化。
2. 构造 2–4 个小窗口（可为明确标注的合成输入），预测形状、数值有限性、mask 行为及时间对应正确；`eval()`/`no_grad()`；固定 seed，记录实际耗时/显存。
3. 验证给定未来水分/气象协变量变化能进入正确的模型通道，利用 shape/forward hook 或输入审计证明字段存在，并报告输出响应大小；输出差异不能被当作生态效应，亦不要求一定显著。验证未来 EVI 被修改时输入/预测不变。
4. 检查目标/协变量标准化：避免对官方内部归一化重复执行不明变换；若外部 scaling，严格 train fit 或仅历史窗口统计并逆变换到 EVI。报告超出合理 EVI 范围的预测比例，不事后随意裁剪来提高性能。
5. 最终输出真实 point/quantile/sample。若不能加载真实权重或安装依赖，模型行标 `BLOCKED/FAILED`；不得以 PyTorch Transformer 或小型随机网络替代并命名为 Moirai。其他已完成基线和模块仍继续运行。

### 7.3 基线与公平对比（P0）

| ID | 方法 | 实现要求 |
|---|---|---|
| A0 | Seasonal Climatology | 仅用起点前合法季节基准 B 输出；基准不足按统一回退。该基线不使用未来扰动，明确其较少信息的参照作用 |
| A1 | XGBoost | 同一 L 与已知情景信息：将历史 EVI/协变量、mask、固定静态属性以及完整 H 槽条件轨迹（或预定义摘要）展开；用 direct multi-horizon 方案，每个 horizon 单独回归或一个 long-format 模型含 lead index；说明是否使用全部情景轨迹；只在 train 拟合 |
| A2 | Bi-GRU | 2层 hidden=64、dropout=0.1 起步，可加 temporal attention；历史编码器接收历史观测，情景编码器仅接收给定未来气候/水分；联合输出 H 槽 EVI。双向编码不得读到未来 EVI；这是 E1 方法启发的 T2 基线，不是其原 4 层 MPDD 实验复刻 |
| A3 | Moirai-small zero-shot | 使用真实预训练权重、统一合法输入，冻结全部参数 |
| A4 | Moirai-small adapted（P1） | 轻量领域适配，若官方微调接口可行优先 head/部分层或 LoRA；明确实际冻结层、训练参数量及损失；否则做独立残差校准并称为 calibration，不冒称微调 |
| A5 | EcoRAG-only | 生态约束检索后的 donor 异常加权，不依赖基础模型；无合格 donor 用预定义季节基线，报告 fallback |
| A6 | Moirai + EcoRAG | K1 + K2 主系统，对同一基础模型无/有检索公平比较 |
| A7 | Bi-GRU + EcoRAG（P1） | 检验检索增益是否特属于 FM；若 Moirai 受阻，允许先运行此项作为替代实验，明确它不是主系统 |
| A8 | Chronos-2（P1） | 若资源允许且官方接口确认支持同等已知未来协变量，作为独立基础模型对照；明确使用的版本和许可 |

训练策略（建议而非已验证超参）：Bi-GRU AdamW、lr=1e-3、batch=32或64、最多30 epoch、patience=5、masked Huber/MAE，验证 masked MAE 早停；XGBoost 初始 max_depth=4/6、learning_rate=0.05、最多300树、验证早停；为各自设固定的小规模验证搜索预算。训练目标覆盖正常和干旱时期；若训练对极端事件重采样，预先定义并在等设置对照中说明。Moirai 适配可从 lr=1e-4 或 1e-5、batch=8、最多10 epoch、patience=3 起试；真实显存不足先降 batch，再调整非核心范围。报告计算预算差异；不把预训练模型的计算成本等同于本领域训练时间。

所有模型以共同的测试窗口和真实有效目标 mask 评价；若某模型失败导致预测缺失，报告 coverage/failure rate，配对比较使用交集且附完整覆盖率，不以难样本剔除美化结果。先用 seed=42 调通，真实 pilot 能力允许时用 42、123、2026 三个种子（zero-shot 只在抽样预测含随机性时重复；保留固定 split）。最终测试不得调参。

## 8. K2：EcoRAG 生态约束历史事件检索增强（主要技术创新候选）

### 8.1 设计定位与知识库

受 TS-RAG 启发，第一轮只实现可解释、可审计、计算量低的输出层检索融合，不必重写 Moirai Transformer 或 ARM。检索对象是**完整历史干旱事件及其后续真实植被异常轨迹**，而不是任意相似曲线。

每个训练 donor 记录：

```text
DonorEvent = {
  donor_id, sample_id, grid_id, forest_type, hydro_event_id, group_id,
  origin, response_end, season_slot, climate_stratum, block_id,
  static_features, climate_normals,
  history_features, history_tensor, history_mask,
  drought_features, paired_weather_water_trajectory,
  response_evi, response_baseline, response_anomaly, response_mask,
  dates, quality_metadata, source_provenance
}
```

其中响应 `response_evi/response_anomaly` 只能作为检索返回后用于融合的 value，永不作为 key、距离特征或科学匹配选择依据。`response_anomaly=(response_evi-B_donor)/B_donor`，B_donor 必须是 donor 自己起点之前的合法基准。仅保存固定 H 槽或可明确对齐的序列；对缺失和跨休眠季保留 mask，不按未知恢复时间进行动态时间伸缩。donor 与 query 按 origin 和生长季相位对齐，不能根据 query 的未来植被最低点对齐。非干旱窗口可不使用事件 RAG，直接退回 K1，单独报告；如果实现普通窗口检索库，必须独立命名和遵守相同规则。

### 8.2 检索模式与过滤

实现两个用途分离的 API：

- `retrieve_for_prediction(query, library, mode, top_k)`：预测增强，主方案同 forest_type、同/相近季节（循环槽差<=2，约32天）、相同或相近气候层，时间/空间/事件排除，质量合格，使用 query 已知历史和给定未来气象/水分。不可利用目标响应。库不足时不自动放宽关键限制；记录 `no_support` 并回退。
- `match_for_science(query, pool, contrast, calipers)`：独立科学匹配，按具体研究问题选择协变量、允许跨类型或跨干旱速度，**不得复用以预测准确性/响应值调出的检索权重作为因果匹配规则**。观测测试样本的相互匹配只服务独立描述/统计分析，不将其响应放入模型检索库。

预测检索候选过滤顺序：fold/时间/事件/空间隔离 → 森林类型/季节/气候层 → 数据质量/合法变量 → 多组距离排序 → 支持度拒绝 → 返回 TopK。任何过滤失败都要记录原因、候选数、覆盖率。气候层如无法取得官方气候分区，可用训练区域长期年均温/年降水的标准化分箱或训练聚类产生近似环境层，并明确它不是正式气候区；用固定训练参数映射其他区域，不能用测试标签拟合。

### 8.3 生态相似度与权重

用训练集 median/IQR 或均值/标准差对距离特征标准化，IQR=0 特征置零或剔除并记录。每组距离按有效变量数归一化，避免维度多的组垄断。可采用 z-score 后的欧氏/RMS 距离作为 V1，不必首轮上 ANN 或深度编码器。建议：

```text
d = 0.25*d_climate + 0.30*d_drought + 0.30*d_history + 0.15*d_environment
```

- `d_climate`：气候背景（长期降水、温度、VPD 等，基准期合法）及当期气候轨迹摘要。
- `d_drought`：给定水分轨迹的最低百分位、下降速度、强度、持续时间、累计亏缺等（完整情景中可计算；真正预报不适用）。只在同一定义和同尺度内比较。
- `d_history`：1/3/6/12个月前期状态、标准化 EVI 异常序列、历史干旱频次/亏缺，优先固定特征 + masked RMS。长历史扩展作为验证选择。
- `d_environment`：DEM、坡度、合法森林属性。经纬度/空间距离可以作为约束，不直接让模型依靠坐标记忆预测结果。

对每组设最少有效特征数及缺失规则；不允许无效维度导致距离人为偏小。主 `K=5`；候选 K=1/3/5/10，温度 tau=0.5/1/2，仅验证选择；至少3个合格 donor 才使用主融合（K=1 单独作为敏感性）。从训练内部 leave-event-out 最近邻距离分布设支持阈值（如95分位），加上组内 caliper（初始标准化差<=1.0，具体按训练预注册）；在独立验证评价覆盖率与极端事件适用性，不对测试放宽。权重 `w_j=softmax(-d_j/tau)`，保存每个距离分量、实际 K、有效样本量 ESS=1/sum(w^2)、donor ID、响应来源、缺失 mask。

### 8.4 V1 融合方法

在 query 的异常空间中融合，避免不同森林的 EVI 基准不一致。令 `A_fm=(V_fm-B_q)/B_q`，`A_rag[h]=sum(w_j*A_j[h]*mask_j[h])/sum(w_j*mask_j[h])`；每个 h 仅用真实有效 donor 槽，分母为0或 ESS/有效 donor 不足则该槽回退 FM。若 query 基准无效则不做异常融合，回退 FM 并记录。

```text
A_final[h] = (1-lambda[h])*A_fm[h] + lambda[h]*A_rag[h]
V_final[h] = B_q[h]*(1+A_final[h])
```

第一轮主模型用常数 `lambda ∈ {0,0.25,0.5,0.75,1}` 在验证集选择（预设主要指标为事件 EVI anomaly MAE 或累计损失绝对误差，二者选一并事先固定，建议 anomaly MAE；另报其他指标）。`lambda=0` 必须数值等同原 FM。无支持时 `lambda[h]=0`，不制造 donor。RAG-only 作为独立基线，fallback 季节基准而不是 FM，以区分模型与检索贡献。

P1 可实现可学习门控 `sigmoid(g(distance_min, distance_mean, ESS, coverage, query_features))`，仅用训练内部 OOF/leave-event-out 预测训练（不能使用同一目标的 in-sample FM 预测欺骗门控），验证选择，测试冻结；P2 再考虑 ARM 风格隐藏层注意力。输出融合不等于概率分布校准，第一轮 EcoRAG 仅提供点预测；没有验证过的概率方法不得把 FM 的区间原封不动贴到 RAG 后的结果上。

### 8.5 K2 消融实验（相同基础模型、相同测试清单）

| ID | 变体 | 科学/技术目的 |
|---|---|---|
| B0 | FM only | 无检索参照 |
| B1 | 生态 RAG-only | 历史类比自身能力 |
| B2 | FM + Random Retrieval | 在同样安全候选集合随机抽取，排除只是额外历史响应信息的作用 |
| B3 | FM + Sequence-only Retrieval | 用相同合法候选库与 K，仅按历史 EVI 序列相似度排序，不用组距离；可另做无生态过滤但仍合规的对照，明确区别 |
| B4 | FM + EcoRAG Full | 完整生态约束方案 |
| B5 | Full minus history group | 验证前期生态信息在检索中的作用 |
| B6 | Full minus drought group | 验证事件轨迹信息的作用 |
| B7 | Full minus climate/environment group | 验证环境相似性；同样保留安全过滤，若放宽生态过滤另标 |
| B8 | K / lambda / support thresholds | 仅验证集调参，冻结后测试；报告支持率、fallback 与性能关系 |

P0 至少运行 B0–B4 以及 B5/B6 中可行的两项；其余标 P1。报告全部样本与共同有支持样本的性能，支持覆盖率不得隐藏。若随机检索与 EcoRAG 效果相当，生态约束创新缺乏支持，应如实记录。若只有少数极端事件支持，不外推为普遍适用。

## 9. K3：生态约束的动态条件反事实模拟

### 9.1 方法边界（强制）

本轮不是 DoFlow 原算法复现，也不是已识别因果模型。将气候→网格水分→植被、历史植被/森林属性→未来植被的关系用来规范情景变量组织，允许生态反馈与未观测混杂存在。采用真实历史 donor 的联合变量块和环境匹配，输出模型条件下的响应差异，不用 `do()` 或 `causal effect` 宣称已识别干预。必须明确气候与土壤水分联合替换的结果是**联合扰动轨迹差异**，不是单独改变干旱速度的严格因果效应。

模型参数在所有情景之间冻结。`CF0` 使用相同起点、相同输入和模型得到事实条件预测；真实观测另列 `observed_factual`，不能把模型 CF0 称为实测。所有情景用相同 H、相同指标代码、相同输出日期与随机种子规则。真实样本之外的组合必须通过支持检查，否则 `UNSUPPORTED`，不输出有生态含义的数值结论。

### 9.2 科学匹配与支持检查（独立于预测检索）

根据研究目标定义哪些变量是比较对象、哪些是背景条件、哪些是联动变量；写出 `docs/scenario_assumptions.md`。匹配仅依据背景和待比较情景的已知属性，不以 donor 后续 EVI、损失、恢复结果选择。匹配尺度由训练集拟合，先 exact match（季节、气候层、需保持的森林类型），再 caliper 与 KNN/最近邻。E1 原研究使用气候、地形及局地坐标约束，本轮可将相距<=约100 km或格点索引差<=10、海拔差<=300m作为跨林型匹配的初始候选限制；需按实际地理、样本支持和任务说明，不能硬套到全国所有比较。

- 背景协变量：长期气候、季节、DEM、坡度、可用土壤属性；森林类型在 RQ2/RQ3 的同类型比较中固定。比较两森林类型的总关联时，不匹配处于其可能作用路径中的所有变量；比较给定干旱暴露下的响应差异时，才匹配干旱条件。
- FD vs SD 情景主匹配初始规则：季节槽差<=2、同气候层、同森林类型；最小水分百分位差<=5pp；持续时间差<=2个 pentad（如果共同支持太少，先报告不支持；可按预注册另跑只约束最低水分/季节的敏感性，不能事后挑显著结果）；历史水分/状态相近。由于速度、持续时间、severity 相关，不假定它们可同时严格相等；报告实际剩余差异。
- 高/正常前期状态：以训练期中同季节、同气候层/森林类型的起点前3个月 EVI 异常分布定义 High >=75分位、Normal 25–75分位；若分位样本不足不形成该层。高状态表示高绿度异常，而非实测高生产力。当前干旱条件匹配，历史气候/水分/植被作为 coherent history block 保留或共同替换；实际不能构造可比的输入组合时拒绝。
- 匹配报告：匹配前后 SMD、分布重叠、距离分布、匹配数、拒绝数、每组独立空间块/事件簇数、重复 donor 使用率、残余协变量差异。SMD 绝对值<=0.1为理想平衡目标，不能达到时不宣称严格可比；可报告探索性结果及残余偏差。不要把显著性检验代替平衡检查。

对每个候选情景执行 `validate_scenario()`：单位/合法范围检查，水分百分位与供水轨迹对应，VPD 从相应温湿轨迹重新计算，日期与季节一致，变化的派生变量重新计算，干旱类型用同一事件算法复核；拼接历史/未来边界的水分和气候跳变需在训练分布内（初始以训练同季节跳变99分位等可解释规则拒绝异常）；对组合特征做训练分布内邻近支持/多组 caliper 检验（仅检查每列 min/max 不够）。跨位置转移百分位/原始水分时不得混用不同 grid 的气候学参考；优先在真实 donor 的联合轨迹及百分位基准下比较，若移植到 anchor 则必须在 anchor 基准上重新计算百分位并核查可比性；不合理就拒绝移植，退回匹配的实际情景比较。所有阈值在验证前冻结或记录独立敏感性。

### 9.3 P0 主要情景

| ID | 构造 | 保持相近/不变 | 输出与解释 |
|---|---|---|---|
| CF0 | 原始输入不变 | 全部 | 事实条件模拟，与真实观测误差对比；重复运行作为无替换单元测试 |
| CF1 | 从匹配历史事件提取快/慢干旱的气象+土壤水分联合轨迹，替换整个情景块 | anchor 历史、类型、环境、季节；强度等尽量匹配 | `delta_loss/trajectory/recovery`，表述为可比条件下不同扰动轨迹的模型估计差异 |
| CF2 | 替换为同类型、相似背景的历史状态块（植被+水分+气候，重算历史特征），高/正常前期状态 | 给定当前扰动轨迹、环境和日期 | 历史状态关联；不能只把历史 EVI 抬高而与历史气候脱节 |
| CF4 | 在共同支持的背景层构造 Fast×High、Fast×Normal、Slow×High、Slow×Normal 四个条件情景 | 相同 anchor/基准规则、共同背景、可比强度，满足边界和支持度 | 交互差异 `(Y_FH-Y_FN)-(Y_SH-Y_SN)`；四组合不全则此 anchor 不计算交互 |

CF4 首选每个 anchor 的共同支持四情景，使用两个历史块与两个扰动块交叉组合，四种都需通过支持检查；若拼接组合缺乏观测支持，另立真实四组共同背景匹配/分层的描述性分析，不将其冒称同一 anchor 反事实。交互 Y 主取固定 H 累计 EVI 损失，辅助最大损失；恢复时间涉及删失，不直接对未恢复者填 H 后计算交互。

前期状态可能改变季节参考的统计基准；CF2/CF4 主对比以 anchor 起点前已冻结的同一 `B_ref` 计算所有情景，另报告绝对 EVI 响应差异；使用各自历史基准作为独立敏感性并解释目标不同，防止分母变化伪造效应。用于 RAG 的 anomaly 转回 EVI 时也必须指定一致、可追溯的基准规则；区分模型输入历史与评价参考，不隐式改变锚点。

### 9.4 P1 情景与反事实稳健性

- CF3 森林类型相关情景：仅对匹配的 PF/NF 使用相互一致的类型、森林属性和历史植被/水分状态块，气候/地形及给定暴露尽量可比；不简单翻转 PF/NF 标签，不声称真实造林转换效应。实际数据仅具备类型和 DEM 时，不把它称为完整森林属性反事实；可先用真实同网格配对的观测差异作为结果。
- CF5 同类相似事件替换（placebo-style sensitivity）：尽量匹配所有拟控制背景及干旱特征，计算情景差异分布。该差异不必严格为零（同类事件仍有真实差异），不能规定必须通过某个预设小效应才报告研究。无替换 CF0 重复必须在固定随机性下完全一致；合成已知无作用变量可构造真正 null sanity test。
- 反事实结果同时在 Bi-GRU（至少一个非 FM 模型）与 Moirai 上运行，比较方向、幅度、模型依赖性。EcoRAG 主情景分析额外比较 (a) 纯 FM、(b) 冻结同一训练候选集合/权重的检索增强、(c) 按相同规则随情景重新检索。若固定集合在某情景下不再满足支持，标无效并回退，不强制融合；分别报告检索变化带来的附加差异。预测检索和情景 donor 若是同一事件，应另外执行排除该 donor 的敏感性，以免模型只是重放 donor 实际响应。

### 9.5 输出与验收

每个 `scenario_id` 保存 `anchor_window_id,contrast_id,history_donor_id,climate_donor_id,model_id,scenario_status,matching_covariates,match_distance,support_scores,reject_reason,baseline_id,retrieval_ids,dates,factual_pred,scenario_pred,delta_trajectory,metric_delta`；可拆成 scenario manifest 和 trajectory parquet。保存输入差异清单，检查未允许改动的字段相等，所有派生特征已重新计算。

P0 要求情景生成、拒绝路径、CF0 恒等、CF1/CF2/CF4 的构造与共同支持检查均有测试；真实样本无共同支持时，`UNSUPPORTED` 是正确结果，不用人工生成貌似真实的情景补齐。先核验模型在真实事实事件上的表现，再报告情景模拟；基础模型质量不足时，情景结果只能作为方法探索。完整 DoFlow 的结构因果图、连续归一化流、反事实恢复假设等仅作为后续研究方向；若有额外精力，仅可在已知模拟 DAG 的合成系统做独立验证，并明确与真实森林结论无关。

## 10. 观测科学分析：不得只依赖模型

在训练/验证集上探索科学现象，冻结主要对比后于独立测试样本确认。所有结果报告原始事件数、有效样本数、空间块数、效应大小、区间和缺失/排除情况。以事件级资料而非滑动窗口作为统计单位。初始确认性主指标：固定12槽累计相对 EVI 损失（loss_cum）；辅助指标：loss_max、resistance、恢复/恢复差时间。不因某个辅助指标显著而事后改为唯一主指标。

| ID | 观测分析 | 必要控制/注意点 |
|---|---|---|
| C1 | FD/SD 水文频率、持续时间、MPDD、恢复统计 | 优势类型网格单独比较；同网格 PF/NF 不重复计水文事件；按可观测年归一 |
| C2 | 相同网格/相似环境下 PF/NF 绿度损失、恢复差异 | 同 hydro_event_id 配对最优；环境匹配、季节、干旱暴露可比；不将配对差异解释为造林因果效应 |
| C3 | 水分恢复与 EVI 恢复滞后 | 报告区间精度、未恢复、无明显损失、休眠季和复合事件；共享水分暴露并不代表真实林分根区水分相同 |
| C4 | 前期 EVI 异常、历史干旱与当前损失的条件关联 | 控制当前干旱强度、季节、气候背景、森林类型；用绝对损失敏感性检查相对指标分母/回归均值问题 |
| C5 | 历史长度 23/46/69 槽 | 统一共同样本；在预测模型和传统统计特征中检验；长窗口增益不自动证明生理生态记忆 |
| C6 | FD/SD × 前期状态，以及森林类型分层 | 先检查共同支持与平衡；观测分组/回归交互与 CF4 比较；不强求显著交互 |
| C7 | 历史重复干旱与累计亏缺 | 同一网格重复事件相关，使用空间/事件组聚类；区分当前连续干旱和前期已完成事件 |

统计方法 P0：真实观测描述、匹配配对差、分层/含交互回归（如 `loss_cum ~ onset_rate + min_percentile + duration + pre_evi_anomaly + prior_drought + forest_type + season + climate_background + onset_rate:pre_evi_anomaly`；根据共线性和研究对比选择项，禁止把强相关的 severity/intensity/duration 全无检查塞入）；固定符号方向和单位，报告共线性、残差及异常点影响。初始采用标准化连续变量；若样本够，P1 使用 GAM/样条及分层混合模型做非线性检验。阈值发现必须在独立样本复核，不以视觉拐点为定论。

恢复分析：恢复日期是区间观测；P0 可先报告区间/删失比例以及仅作为描述的已恢复样本统计，禁止后者代表整体。若条件允许，使用支持区间/右删失的生存分析方法，明确起点、风险集、截断/重复事件处理；普通 Kaplan-Meier 不能未经处理直接使用区间删失数据或把未恢复样本当作已恢复。无法可靠拟合时报告限制。

不确定性：以空间块及事件簇为重采样单位，不对每个遥感槽独立 bootstrap。初始 pilot 500次 bootstrap（smoke 50次），完整实验可1000次；空间块数量不足时明确区间不可靠；对配对样本整对重采样。以效应大小及95%区间为主，若同时进行多个确认性检验，预先定义检验族并用 BH-FDR 等校正。建议少于30个有效事件或少于5个独立空间块的分层只标探索性（此为工程最低提示，不代表达到统计功效）；报告实际精度而非宣称门槛足以支持科学结论。模型预测置信区间、观测效应抽样区间和情景模型差异不确定性必须区分。

## 11. 实验评价、消融及稳健性矩阵

### 11.1 主要模型评价

固定训练/验证/测试清单、相同目标和 mask，按 fold / split / model / seed 记录：

| 指标 | 定义/报告要求 |
|---|---|
| EVI MAE、RMSE、R² | 原始 EVI 尺度；报告 pooled 与按事件/样本宏平均，R² 在无方差时 NA |
| Anomaly MAE | 统一 B 计算，相对异常尺度；重点避免模型仅学到季节性 |
| Extreme-event MAE | 训练定义极端干旱子集，报告样本数及覆盖率 |
| Peak loss error | 预测与观测 loss_max 的绝对误差、方向偏差 |
| Cumulative loss error | 预测与观测 loss_cum 的绝对误差、方向偏差；同一真实有效槽 mask 比较，不将缺测填零 |
| Peak timing error | 最低响应槽时间差，单位槽和约略天数；不可解释为精确到日 |
| Recovery error | 仅可比较的有恢复区间样本报告区间距离/命中率，另报告未恢复分类/删失比例；不强行对全部算普通 MAE |
| q10/q90 coverage、pinball loss、CRPS（若支持） | 仅真实概率输出；报告区间宽度和覆盖率，不将逐点区间当作联合生态轨迹概率 |
| Run time、params、peak memory、coverage | 实际测量、硬件与批量大小；失败/缺测如实报告 |

对 EcoRAG 相对于同一 FM 的增益，按事件配对计算 `MAE_base-MAE_rag`、`loss_error_base-loss_error_rag` 等，并按空间块 bootstrap 区间；不只报告平均百分比。报告全部测试样本、共同覆盖集、极端子集、PF/NF、FD/SD 四个基本类型组合（样本不足标注）。若目标/预测缺失，使用明确 mask 规则，列出 denominators。FM 点预测的区间可来自真实样本/分位数；情景差异或累计损失不确定性需要保留时间相关性的残差块重采样或模型集合，并注明第一轮近似性，不独立采样各槽分位数构造虚假联合轨迹。

### 11.2 优先实验清单（真实 pilot）

| ID | 实验 | 输入与对照 | 优先级 |
|---|---|---|---|
| E01 | 数据与事件验证 | QC、手工边界测试、E1 描述性统计 | P0 |
| E02 | 观测生态指标与配对 | C1–C4，真实样本，主累计损失 | P0 |
| E03 | 基础模型比较 | A0–A3，固定 L=46/H=12，T 协议；S 支持时同跑 | P0 |
| E04 | 检索增强 | A5/A6 + B0–B4，检索库与时间隔离 | P0 |
| E05 | 检索消融 | B5/B6，其他 B7/B8 P1；只在验证选 K/lambda | P0/P1 |
| E06 | 历史长度 | 23/46/69，共同样本，至少 FM 与一个传统基线 | P0（资源受限可先23/46） |
| E07 | 情景模拟 | CF0/CF1/CF2/CF4，至少纯 FM 与基线；RAG 对照及支持率 | P0 |
| E08 | 观测交互及模型核验 | C6，匹配/回归与 CF4 方向幅度比较 | P0（支持不足只报告） |
| E09 | 稳健性 | QA/森林面积阈值、干旱阈值/基准、恢复85/90/95%、历史长度，优先关键科学结论而非全组合 | P0 至少恢复阈值和一个干旱定义敏感性，其余P1 |
| E10 | 跨区域/极端事件 | S、极端干旱测试；ST 可选 | P0（支持度不足标明） |
| E11 | 领域适配和额外产品 | A4/A7/A8、NDVI/GPP、GLDAS | P1 |
| E12 | 完整 DoFlow / 隐藏层 RAG | 仅在有理由、资源和验证协议时另行设计 | P2，不阻塞 |

预先固定验证选择指标、候选超参预算与主科学对比。科学敏感性每次仅改变对应预设参数并注明是否需重新生成事件、划分、模型和检索库；如果标签或输入改变，重新构造受影响产物，而不是直接套用旧 cache。避免在极小 pilot 做数百组搜索。

## 12. 三种运行配置、算力控制与阶段门槛

### 12.1 `smoke.yaml`：无真实数据时也可执行的工程测试

合成数据只用于验证模块功能和检测泄漏，绝不用于森林生态科学结论。生成固定 seed 的 40–60 个虚拟气象网格（两种虚拟 forest_type），参考期1981–2000与研究期2001–2020，带季节性、相关气象/水分变量、已知 FD/SD 脉冲、已知植被响应/恢复规则、缺测及重复干旱。可缩小网格数或模型窗口数但保留真实日期规则与 split 测试。明确写出生成公式、预设效应/零效应案例，使用独立目录 `data/synthetic`。不要编造中国真实坐标对应的林型；可用虚拟平面网格或标 synthetic 坐标，不生成误导性地图。模拟情景中的已知效应只检验实现逻辑，不证明真实因果或方法先进性。

Smoke 目标：pytest 全部通过；完整数据→事件→窗口→划分→基线→检索→情景→评估→报告；如权重可访问，真实 Moirai 权重对少量合成窗口推理；否则单独标 Moirai blocked，并运行合成基线流程。训练极少 epoch、少量窗口；不得用 smoke 的指标与真实论文对比。

### 12.2 `real_pilot.yaml`：第一轮主要研究

```yaml
run:
  data_mode: real
  seed: 42
  extra_seeds: [123, 2026]
  max_workers: 4
  resume: true
  device: auto
data:
  analysis_start: '2001-01-01'
  analysis_end: '2020-12-31'
  moisture_reference_start: '1981-01-01'
  moisture_reference_end: '2000-12-31'
  grid_resolution_deg: 0.1
  pilot_grids_min: 100
  pilot_grids_target: 300
  min_forest_fraction: 0.20
  min_qa_area_fraction: 0.60
  target: EVI
  forest_map_policy: past_reference_year
  allow_synthetic_fallback_in_real_run: false
ecology:
  pentads_per_year: 73
  drought_start_percentile: 40
  drought_low_percentile: 20
  min_drought_pentads: 4
  flash_rate_pp_per_pentad: 5
  baseline_min_years: 3
  baseline_min_evi: 0.10
  loss_detection_fraction: 0.10
  recovery_ratio: 0.90
  recovery_consecutive_slots: 2
  min_target_coverage: 0.75
split:
  protocol: temporal
  train_target_end: '2012-12-31'
  val_target_end: '2015-12-31'
  test_target_end: '2020-12-31'
  spatial_block_deg: 2.0
  spatial_buffer_km: 50
model:
  context_length: 46
  context_candidates: [23, 46, 69]
  prediction_length: 12
  train_stride_slots: 4
  min_history_coverage: 0.70
  moirai_checkpoint: Salesforce/moirai-1.1-R-small
  moirai_patch_size: null  # preflight确认实际允许值，在验证前写入resolved配置
  moirai_num_samples: 100
  moirai_batch_size: 8
  bigru_hidden: 64
  bigru_layers: 2
  bigru_max_epochs: 30
  early_stop_patience: 5
retrieval:
  train_only: true
  donor_must_end_before_origin: true
  k: 5
  k_candidates: [1, 3, 5, 10]
  min_donors: 3
  weights: {climate: 0.25, drought: 0.30, history: 0.30, environment: 0.15}
  tau_candidates: [0.5, 1.0, 2.0]
  lambda_candidates: [0, 0.25, 0.5, 0.75, 1.0]
  season_caliper_slots: 2
  support_train_distance_quantile: 0.95
scenarios:
  required: [CF0, CF1, CF2, CF4]
  min_percentile_caliper_pp: 5
  duration_caliper_pentads: 2
  elevation_caliper_m: 300
  high_history_quantile: 0.75
  normal_history_quantiles: [0.25, 0.75]
  reject_unsupported: true
analysis:
  primary_model_selection_metric: anomaly_mae
  primary_scientific_endpoint: loss_cum
  bootstrap_replicates: 500
  min_stratum_events: 30
  min_stratum_blocks: 5
```

配置中的 `null`、阈值和设备必须在执行前解析为实际值；模型与检索超参由验证选择。pilot 真实数据不足100个网格也可运行实际可得的小样本，标 `real_micro_pilot` 并限制解释；不能生成虚假样本补到目标数量。记录真实数据覆盖和失败原因。

### 12.3 `real_full.yaml`：仅在 pilot 稳定后

扩大到1000–3000个有效 forest samples，保持同一数据协议，增加空间/联合测试、额外种子和 P1；仅在用户已有本地资源支持时执行。估算下载/存储与训练资源，分批缓存、记录峰值，不默认全量下载或新增付费资源。若数据规模大，可按 grid/year 分区 Parquet、迭代生成窗口，检索分层候选后用批向量距离或索引；先保证正确性再优化。

### 12.4 阶段门槛（Gate）

| Gate | 要求 | 不通过处理 |
|---|---|---|
| G0 环境和来源 | 输入/依赖/权重来源清单与实际状态明确，原始数据未覆盖 | 修正或记录 blocked，继续独立可行任务 |
| G1 数据契约 | 至少一个完整真实样本可追溯；schema、CRS、单位、质量、时间对齐测试；若无真实数据则仅 synthetic pass | 不能启动真实科学结论；提供下载/放置说明 |
| G2 生态表征 | FD/SD 规则测试、恢复删失测试、真实事件覆盖报告、split/泄漏审计通过 | 修复再建模型；无有效事件则报告不支持 |
| G3 基线与 FM | 真实有效预测，shape/mask/同等信息；Moirai 真实权重加载有证据 | FM受阻时仅完成基线流程，主系统标未完整；性能差也如实报告 |
| G4 检索 | donor合规率100%、可追溯、fallback 与 lambda=0 测试通过；真实增益和覆盖率可计算 | 若无增益或覆盖低，不继续复杂 ARM；分析原因并决定保留/降级 |
| G5 情景 | CF0恒等、共同支持/拒绝机制、派生变量一致、观测对照与模型质量报告 | 不支持的情景不输出效应；因果不确定性不隐瞒 |
| G6 科学发现 | 真实独立数据支持、样本/区间/稳健性明确，所有主指标和负结果完整 | 仅标探索性或无法判断，不以模型结果代替生态证据 |

G0–G5 是工程/方法可行性门槛，G6 是科学结论门槛；即使 G0–G5 全过，也不代表存在发表级创新或结果显著。任何 `SYNTHETIC_SMOKE` 成功都不能代替 G1–G6 的真实数据验证。

## 13. 测试、执行命令与结果目录（必须交付）

### 13.1 必需单元测试与集成测试

请使用 pytest，并在 `reports/test_report.md` 保存实际测试命令、通过/失败/跳过数及失败日志。至少覆盖：

| 测试文件 | 必须检查 |
|---|---|
| `test_data_schema.py` | 主键、单位、时间顺序、森林类型编码、NoData、QA mask、同网格共享气象、真实/合成隔离 |
| `test_temporal.py` | 闰年、年末槽长、pentad跨年、气象与MODIS合成区间对齐、历史槽完整性、未来五日均值不进入历史 |
| `test_drought.py` | 手工FD/SD、最小长度、首次最低值、边界、缺测、删失、跨月MPDD、百分位ties |
| `test_ecological_metrics.py` | 基准只用起点前数据，低基准无效，已知损失累计值，恢复区间、无损失、右删失、重复干旱和休眠季 |
| `test_splits.py` | 时间目标不跨split，同网格PF/NF和同事件不分离，空间块与buffer隔离，scaler只训练集 |
| `test_leakage.py` | 修改未来EVI/NDVI/QA/恢复标签不影响输入/预测/检索；禁止检索自身、同组、未来donor、测试区donor；失败时停止评价 |
| `test_models.py` | 输入/输出shape、mask监督、预测日期/尺度、Moirai真实权重（网络受限可明确skip）、给定协变量真实进入模型、无目标泄漏 |
| `test_retrieval.py` | TopK正确、过滤先于排序、距离分组归一、权重和、缺失mask、无候选fallback、lambda=0恒等、序列对齐、无响应值检索 |
| `test_scenarios.py` | CF0恒等，固定字段未变化，donor联动变量一致，超支持组合拒绝，边界跳变检查，CF4四组合完整才计算，固定基准 |
| `test_evaluation.py` | 同一真实mask、公平窗口交集、无方差R²、删失不填假值、已知配对差与bootstrap单元、结果状态不伪造 |
| `test_end_to_end.py` | 小型合成流程真实执行，输出完整manifest及必要文件，失败路径与resume缓存正确；有条件再加真实微样本集成测试 |

必须有负向测试：有意注入泄漏 donor、非法类别、跨 split 事件、无共同支持场景、未来目标字段、缺失基准，确认程序能够拒绝而非正常通过。不要用跳过全部测试、永远 True 的测试或 mock Moirai 来声称真实模型成功。

### 13.2 运行顺序与命令

以下为拟定统一命令契约，需要实际实现这些入口或提供清楚的一一映射，不能只把命令写进 README 而未实现。首先根据当前工作目录实际情况调整虚拟环境命令（Windows/Linux），再运行。

```bash
# 1. 环境和数据检查（生成来源、资源、缺失凭据报告）
python -m ecofm.cli preflight --config configs/real_pilot.yaml

# 2. 合成工程测试；真实数据不可用时也要执行
python -m ecofm.cli run --config configs/smoke.yaml
python -m pytest -q

# 3. 真实数据获取或本地数据导入；只在权限和资源允许时
python -m ecofm.cli acquire --config configs/real_pilot.yaml
python -m ecofm.cli prepare --config configs/real_pilot.yaml
python -m ecofm.cli events --config configs/real_pilot.yaml
python -m ecofm.cli split --config configs/real_pilot.yaml

# 4. 冻结划分和配置后运行模型、检索和情景
python -m ecofm.cli fit --config configs/real_pilot.yaml
python -m ecofm.cli retrieve --config configs/real_pilot.yaml
python -m ecofm.cli scenario --config configs/real_pilot.yaml
python -m ecofm.cli evaluate --config configs/real_pilot.yaml
python -m ecofm.cli report --config configs/real_pilot.yaml

# 或者单命令端到端、支持断点恢复
python -m ecofm.cli run --config configs/real_pilot.yaml --resume
```

README 必须给出安装、editable package、运行目录、输入文件、GEE/CDS/Earthdata合规认证方法、手动 CVP 放置路径、GPU/CPU 模式、真实小样本示例、失败恢复办法。若真实数据需要用户人工下载，生成 `reports/data_acquisition_blockers.md`，列出明确网址、期望文件名/目录、产品版本/波段/区域/年份、最小导出命令及检查脚本；不要写未经验证的直接下载 URL。若外部网络不可用，提供在有网络机器上执行的等价步骤和本地导入方式。

执行优先级：已有真实数据时先做小样本数据管线和 smoke → G2/G3 → 真实 pilot T 协议 → K2 → K3 → 独立观测分析和 S/敏感性；如资源不足，按 P0 重要性优先完成最小完整链条，真实缺失的步骤标明。可同时运行互不依赖的任务，但不要同时在多个阶段盲目占满显存或磁盘。

### 13.3 必须保存的实验产物

每次 run 在 `artifacts/<data_mode>/<run_id>/` 中保留下列产物；文件名允许适配已有项目，但必须提供映射。缺失产物在 manifest 中有明确状态和原因，不生成虚假占位数据表。

| 产物 | 内容 |
|---|---|
| `manifest.json`、`config_resolved.yaml` | run_id、数据/代码/模型版本和hash、fold、seed、设备、参数、实际命令、每阶段状态、是否synthetic |
| `data/source_manifest.csv` | 数据来源、实际下载/本地状态、版本、许可、校验和、覆盖范围 |
| `data/quality_report.csv` | 各变量/年份/林型/区域有效率、样本流失和失败原因 |
| `data/samples.parquet`, `drought_events.parquet`, `eco_events.parquet` | 样本、事件、指标及完整 provenance |
| `data/split_manifest.parquet`, `reports/leakage_audit.md` | 冻结划分、过滤、全部泄漏测试结果 |
| `checkpoints/` | 真正保存的基线/领域适配权重、训练日志；zero-shot 则记录官方权重路径与revision，不必重复复制 |
| `predictions/predictions.parquet` | window_id、model、fold、seed、horizon、日期、真实/预测值、mask、quantile（如有） |
| `retrieval/retrieval_audit.parquet` | query、donor、距离组分、权重、候选与拒绝原因、支持度、回退状态 |
| `scenarios/scenario_manifest.parquet`, `scenario_trajectories.parquet` | 场景输入来源、支持度、拒绝、事实/情景响应与差异 |
| `tables/model_metrics.csv` | 所有模型与分层的真实评价指标、覆盖率、样本数 |
| `tables/ablation_metrics.csv` | B0–B8、历史长度比较、paired improvement、区间 |
| `tables/science_results.csv` | C1–C7、匹配效应/回归关联、置信区间、删失、SMD、分层样本量 |
| `tables/counterfactual_results.csv` | CF0–CF5 对比、拒绝与支持率、delta与区间、模型敏感性 |
| `tables/robustness.csv` | 各阈值、区域、模型与数据敏感性结果，明确不同协议 |
| `reports/round1_report.md` | 本轮最终科研实验报告（见14节） |

模型、数据和统计代码必须可独立重跑；禁止仅提供 notebook 的执行输出而无可复现脚本。保存全部主结果与负结果。图形不是 P0 验收的必要条件；如实际生成图，必须由上述真实表格/预测文件绘制，标记样本来源、单位、分组与不确定性，合成图明确水印/标题，禁止手动编造科研图。

## 14. 最终报告模板与本轮决策规则

### 14.1 `round1_report.md` 应有以下固定章节

1. **执行摘要**：实际完成的 Gate、真实/合成模式、模型可用性、主要阻塞。用 `PASS/BLOCKED/FAILED/NOT_RUN/UNSUPPORTED/INSUFFICIENT_SUPPORT` 区分技术失败与科学支持不足。
2. **复现信息**：运行环境、实际 Python/依赖/设备、数据产品版本、时间空间覆盖、文件清单、实际命令、git diff/commit、模型来源与许可；说明与三篇计算机论文及三篇生态论文的不同。
3. **数据与生态事件**：样本流失表、每类样本/事件数、QA、FD/SD 描述性统计、EVI基准有效率、恢复删失比例、研究区域代表性；不得把 pilot 当全国结论。
4. **划分和泄漏审计**：时间/空间/事件分组、各 fold 的样本数、训练知识库合法性、未来目标不变性测试、实际失败情况。
5. **基础模型与 EcoRAG 结果**：A0–A8、B0–B8、极端/普通、全部/共同支持样本、每类覆盖率、误差区间、历史窗口、实际算力和运行时间；未运行留状态，不编造指标。
6. **科学观测结果**：RQ1–RQ3 对应的真实样本比较、效应大小、置信区间、共线性/匹配平衡/删失、绝对异常与相对异常差异、样本支持。
7. **动态情景模拟**：CF0/CF1/CF2/CF4、CF3/CF5如可行，构造与拒绝比例、joint support、固定/变化检索、模型间一致性、观测印证或不一致。只能在科学支持允许的范围内解释。
8. **鲁棒性与局限**：不同阈值、时间尺度、空间样本、事件选择、预训练权重潜在训练数据重叠风险（不能保证原预训练库没有目标区域相关时序，记录已知来源和未知范围）、再分析水分代理、遥感QA、未观测混杂、森林标签时间、计算/下载限制。
9. **下一步研究决策**：逐项填以下决策表，说明支持证据和反证；给出后续要做的最小实验，不预设最终论文结论或宣称已达到投稿水平。
10. **实际复现指令**：从本地数据路径到重跑某个模型/实验/报告的可执行命令，附失败日志路径和待人工操作清单。

### 14.2 研究结论与下一轮技术选择的决策表

| 待判断问题 | 要求的证据 | 下一轮决策 |
|---|---|---|
| 数据是否支撑事件级森林生态响应？ | 真实PF/NF标签、有效水文与EVI重叠、足够独立事件及QA、删失可解释 | 是：进入扩大样本；否：优先解决数据/时间尺度，必要时选择8天产品 |
| 基础模型是否有额外价值？ | 与强基线公平比较；事件异常/累计损失/跨时空性能及不确定性 | 有：保留FM；弱：尝试小规模领域适配或替换模型；无：不为大模型概念强行保留 |
| EcoRAG是否值得作为技术创新？ | 独立测试上的配对增益、相对随机/普通序列检索的差异、极端事件覆盖、合规率 | 有：下一轮研究更强融合/检索编码；无：分析距离与库支持或退化为证据检索工具，不直接堆叠ARM |
| RQ1 恢复解耦是否值得深化？ | 真实观测存在可辨认的恢复时间差，独立分层/阈值稳定，考虑观测区间与删失 | 有：深化水文—冠层响应；无/不确定：缩减或换更高时间分辨率 |
| RQ2 生态历史是否提供额外信息？ | 相同样本长短窗口比较、历史特征的真实条件关联、控制季节性和当前暴露 | 有：生态记忆作为核心候选；只有预测增益：只称历史信息有预测价值；无：重新审查历史窗口和主问题 |
| RQ3 交互是否具有可信支持？ | 四组共同支持、匹配平衡、独立观测与模型差异、不确定性及敏感性 | 有：深化条件依赖；不足：报告不可判断，不扩大为阈值或因果机制 |
| 动态情景框架是否可靠？ | 事实预测质量、情景支持、无替换恒等、模型/检索敏感性 | 有：保留；不稳定：仅作探索性结果；不具备可识别因果图时不移植完整DoFlow |

**第一轮成功的定义**：形成一套真实可运行、可审计的系统，并提供足以决定后续研究方向的证据。科学问题可以有正结果、负结果或证据不足。不要用任何合成结果、未运行的代码或只出现在模型模拟中的现象声称获得森林生态规律。

## 15. Codex 最终回复要求

在当前授权工作空间内尽可能完成上述 P0 后，向用户返回简明、基于实际状态的总结：

- 已创建/修改的主要文件与目录，入口命令和可复现说明。
- 实际执行的实验、真实数据数量与范围、模型权重和测试状态；区分合成与真实。
- G0–G6 每项状态，以及关键表格和报告所在路径。
- 目前发现的关键模型问题与生态科学线索（若仅有合成或缺乏真实证据，明确没有获得科学结论）。
- 无法完成的任务、阻塞证据、用户需要提供的最小输入（例如CVP文件、已认证GEE项目、模型权重缓存）。
- 建议下一轮优先执行的1–3个实验，依据实际结果，不继续无目的地扩充模型。

现在开始执行：先检查当前项目与环境、阅读现有数据清单，建立任务状态与文献映射；然后按 Gate 实现并真实运行可完成的阶段。不要只回复方案摘要。
