# Forest Ecosystems AutoResearch：基于全国真实森林数据的开放式科学发现实验

## 1. 研究任务

Seed Paper：**Understanding flash drought variations in China's planted and natural forests through machine learning counterfactual analysis**（Yang et al., Forest Ecosystems, 2026）。

- 原文：https://doi.org/10.1016/j.fecs.2026.100462
- SciOpen：https://www.sciopen.com/article/10.1016/j.fecs.2026.100462
- 当前项目：https://github.com/tobyal/paper_ope1
- 实验设备：服务器上的 NVIDIA RTX A6000 × 4（每卡 48 GB，启动前确认实际空闲资源）。

请仔细阅读母论文、当前仓库、Stage 1C 冻结数据说明及相关领域文献，充分理解森林类型、干旱识别、植被响应、环境控制和模型归因的科学含义。

我们的研究任务是：**在现有全国多源真实森林数据和可验证的观测约束下，系统探索中国人工林与天然林在不同干旱过程、背景环境和历史状态下的水文暴露及生态响应差异，识别稳定的科学现象、条件依赖关系及可能的解释，并判断哪些规律值得进一步研究。**

母论文是科学问题和研究范式的起点，不是必须改进的算法。其核心研究对象是土壤湿度干旱风险；现有数据还允许研究森林绿度、生产力以及旱后恢复等响应。允许根据证据选择其中最有信息价值的主线，不要求同时完成所有问题，也不要求发现与母论文相反的结论。

本轮是 **exploratory scientific discovery（探索性科学发现）**，不是既定论文方案的验证，更不是单纯的模型性能竞赛。暂不要求提出论文创新点、Research Gap、研究故事或最终论文标题，不因方法缺少算法原创性而停止探索。保持科学诚实、记录竞争性解释，并为后续独立检验保留证据和样本。

## 2. 数据边界与输入输出

### 2.1 固定研究边界

以 Stage 1C 的 `final_research_dataset_v1` 为唯一主数据版本，正式状态为 `FINAL_DATASET_READY` / `frozen=true`。不要使用旧 Round 1 的合成数据替代真实研究数据，不需要重新下载已完成的全国数据。

服务器正式数据目录：

`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1/data/processed/final_research_dataset_v1`

对应冻结元数据：

`/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1/data/metadata/final_dataset_v1`

首先读取仓库 `forest_ecosystem_stage1/README.md`、`reports/stage1c_final_report.md`、`reports/final_dataset_limitations.md`、`reports/stage1c_data_availability_assessment.md`、`data/metadata/final_dataset_v1/variable_dictionary.yaml`（均相对 Stage 1C 根目录）及其权威验收、空间注册表和分区清单。实际服务器存在时核对版本、路径、schema、主键、时间支持和必要哈希；Git 克隆本身不包含完整观测表。

现有冻结范围包括 31,837 个 0.1° 气象网格、47,539 个历史森林类型组合；1981–2020 气象，2003–2020 生态观测。具体科学样本数由森林历史身份、覆盖、QA 和事件窗口确定，不得把获取范围或全部记录当成独立有效样本。不得修改 v1；衍生数据、实验代码、模型和结果写入独立目录。默认不增加外部数据，缺失变量或外部验证需求登记为后续候选；不为获得某种结果改变冻结边界。

### 2.2 输入

| 数据表 | 主要信息 |
|---|---|
| `forest_grid_attributes` | CVP 七期 1 km 森林身份、PF/NF 面积、历史稳定性和资格标志 |
| `climate_daily` / `hydrology_pentad` | ERA5-Land 日尺度及五日尺度温度、降水、辐射、VPD 近似、三层土壤湿度及根区水分 |
| `ecological_timeseries` | 2003–2020 分森林类型 EVI、GPP、共同空间支持、实际观测/合成期时间、有效面积、QA |
| `forest_annual_attributes` | 地形、土地覆盖组成及时间支持信息；林龄状态不等于真实林龄 |
| `disturbance_history` | 火灾、年度森林损失及覆盖信息 |
| `sif_validation` | 粗尺度混合 SIF 观测及质量和覆盖信息，仅适用于其真实空间/时间支持 |

允许自主处理、构建事件、提取特征、组织数据、调整时间窗口和表示形式；每种表示保留来源、物理单位和样本关系。不得虚构当前没有的林龄、冠层高度、LAI、AGB、土壤养分、风速、PET 或独立土壤水分产品。D5 已明确不采用。

特别注意：同一 `grid_id` 的 PF/NF 共享同一套 ERA5-Land 气象和土壤湿度，它们不是两份独立分林型水文观测；EVI/GPP 才具有各自的林型面积支持。用 `hydro_event_id` 标识唯一水文事件，用 `grid_id × forest_type × event_id` 标识生态响应样本，同一网格的两类样本必须保持成组。不得将同网格相同土壤湿度解释成林型分别观测到的水文机制。

### 2.3 输出

本任务没有唯一的模型输出。实验应围绕下列可测量对象形成输出，Codex 可根据真实证据选择、增加或调整具体指标：

- 水文暴露：FD/SD 及连续干旱强化速度、频率、强度、持续时间、土壤水分恢复和 MPDD；按网格计算，再按合法森林身份分层。
- 生态响应：EVI/GPP 的季节异常、抵抗或损失程度、峰值下降、响应滞后、累计损失、恢复时间/恢复率及水分恢复后持续异常。保留原始观测支持与未恢复删失。
- 条件关系：人工林和天然林的配对差异、不同干旱和背景条件下的效应量/关联量、响应曲线、交互、适用范围及不确定性。
- 可选模型：干旱或生态响应的重建、预测、条件情景模拟和特征归因；提供独立测试结果及情景支持范围。
- 本轮主要交付：具有明确科学含义的候选发现及其完整证据、反例、负面结果和下一轮可检验假设；不是模型排行榜。

## 3. 实验目标

优先通过实验获得可靠、可解释、可复现且具有进一步研究价值的信息。重点关注：

- 两类森林在相同或相似干旱暴露下是否有不同生态响应；
- 干旱形成速度、强度、持续时间、季节、前期水分及后期降水/VPD 与森林响应之间的关系；
- 水文干旱与生态损失/恢复是否一致，不同生态指标是否具有相同的响应方向和时间尺度；
- 历史干旱、气候背景、森林组成、地形和已知扰动能否解释异质性；
- 原论文现象在当前共同数据边界和替代定义下的适用性；
- 使用更好的统计或机器学习工具，能否提高科学关系估计、条件情景预测或外推的可靠性。

以上均是探索入口，不是预设结论，也不是必须逐项证明的科学假设。允许发现无明显林型差异、地区反转、指标不一致、样本不充分或复杂模型没有额外价值。不要以显著结果数量、反转幅度、R² 最大化或拟合出的因果效应作为全局搜索目标。

评价优先级为：数据和研究设计有效性 > 真实现象稳定性/效应量及不确定性 > 区分替代解释的能力 > 模型性能和资源效率。科学重要性与新颖性在本轮只作暂定备注，不作为过滤条件。

## 4. 开放式探索空间

不要将任务理解为固定 Bi-GRU、KNN、SHAP、Moirai 或 EcoRAG 的改进。本轮可从数据、科学问题和计算方法三个层面自主探索。下表是研究环节而非强制架构或完整实验清单。

| 环节 | 核心探索目标 | 可选路径（非限定） |
|---|---|---|
| A. 干旱及扰动表征 | 如何准确刻画外部水分压力及事件差异？ | 母论文 FD/SD 定义、连续强化速度、分层土壤水分、累计水分亏缺、复合高温/VPD、重复干旱；只比较物理合理且事先登记的定义 |
| B. 植被响应表征 | 干旱暴露如何转化为生态影响？ | 季节基线、事件对齐复合、EVI/GPP 异常、峰值/累计损失、响应与恢复滞后；可考虑 SIF 网格级辅助检验 |
| C. 公平比较和环境控制 | 如何在合理的对照条件下识别差异？ | 同网格同事件 PF/NF 配对、跨网格匹配、分层回归、固定/混合效应、重叠加权；检查协变量平衡及共同支持 |
| D. 异质性与非线性探索 | 总体关系在什么条件下成立或改变？ | 连续响应曲线、GAM、树模型、交互、分区域/气候背景、候选阈值、异质性森林；搜索出的阈值必须独立验证 |
| E. 时间动态及历史状态 | 是否需要考虑之前或之后发生的事件才能理解当前响应？ | 分布滞后、历史窗口、干旱间隔、恢复前再受扰动、响应轨迹、生态记忆代理；不把历史预测增益当成已证明的生理记忆 |
| F. 代理模型与预测 | 在指定信息条件下，如何更可靠地模拟生态动态？ | 季节基线、线性/GAM、XGBoost、GRU/LSTM、TCN、Transformer、概率模型或现有基础模型及检索；相同输入预算、目标、划分下公平比较 |
| G. 归因及条件情景 | 如何区分候选解释，评估改变特定条件对应的模型差异？ | 条件情景、配对替换、安慰剂、ALE/SHAP、DML/因果森林（在条件成立时）；限制在共同支持，不将模型响应冒充因果效应 |
| H. 稳健性及证伪 | 哪些规律不依赖单一数据处理选择、样本区域或模型？ | 时间/空间外推、替代基线和水文定义、面积权重、共同 QA、2014 GPP 修复敏感性、删失/缺失、负对照、空间块 bootstrap、多重比较 |

允许重新划分、合并、删除或增加环节；允许完全改变原论文的求解范式。不要为了完成表格而平均分配资源，不需要把每一种模型全部训练一遍。参考文献用于启发问题、分析方法和证据设计，而非要求按论文顺序实现。

## 5. 实验执行

### 5.1 建立可信起点

1. 检查冻结数据、计算环境、空闲 GPU/CPU/内存/磁盘，明确变量的物理意义、日期、QA、缺失及主键。建立可重复运行的事件和响应队列，并输出样本流图对应的机器可读计数及剔除原因。
2. 复现母论文在当前数据上能够实现的历史干旱统计核心：事件识别、按林型区域统计频率/持续时间/恢复及 MPDD、区域差异；先核查原文方法再编写实现和单元测试。原文 1990–2024/1990–2023、完整森林属性、气候区和 GLDAS 等与当前数据不完全一致，故只称共同边界下的可比重做（adapted replication），不要声称严格复现。水文百分位参考期可将母论文历史统计口径与固定历史参考期并列；涉及预测/独立验证时禁止使用测试期统计量构建训练特征。用当前 EVI/GPP 和现有字段构建另外的生态响应基线，不强行把原文 MPDD 指标与 EVI/GPP 精度比较。
3. 先进行低成本真实数据分析：同一干旱事件的 PF/NF 双类配对、基本事件轨迹/损失/恢复统计以及环境分层。核查样本支持和可能的反例；以简单基线作为后续方法的参照。允许水文统计与生态响应探索并行开展，不要求先完成整个原论文模型复现。

### 5.2 划分探索与检验数据

在查看新的科学结果前，登记初始研究协议、事件定义、指标、划分和随机种子。建议将 2003–2014 用于发现和训练，2015–2016 用于调参/内部验证，2017–2020 用于留出的时间确认；同时固定独立空间块留出，用独立时间、空间及必要时联合留出评估泛化。上述年份为起始建议，若存在真实覆盖或事件窗口问题，可在查看目标结果之前基于数据可用性调整并记录原因；不要为了效应方向更换划分。若此前项目已访问部分留出数据的结果，登记污染并重新寻找未使用的验证块/年份。

同一网格所有林型及相关事件不得跨空间训练/测试；时间目标窗口及复合/恢复支持不得跨越边界，留出必要缓冲。训练、验证、探索和最终确认分开；探索轮不反复访问最终确认集。对同一事件、同一区域相关性采用成组或空间块处理，避免逐观测行 bootstrap 和伪重复。任何事件定义、阈值、分组、指标或模型选择改变都要有版本记录；探索性统计可报告调整后结果与全部尝试，但最终确认只能针对事先固定的少数候选发现进行。若本轮尚未固定最终问题，可保留确认集完全未使用，交付下一轮验证协议。

### 5.3 自主迭代

按照“初步现象 → 竞争性解释 → 最有区分力的实验 → 证据更新 → 下一轮资源选择”的方式自主执行。

每一轮不必固定实验数量。对有希望且样本支持足够的方向扩大真实数据分析、检查不同指标/环境和验证稳健性；对无效模型、低支持分层或由数据产品/测量方式解释的现象记录并停止投入。允许简单统计结果引导后续深度学习，也允许模型残差、非线性或交互作为探索线索，再回到真实观测检验；不能把模型生成的虚拟规律直接作为生态发现。

模型任务需明确是历史重建、给定气候轨迹的条件模拟，还是提前预测。历史重建可使用相应时间范围内已知气候，但不得将目标或其直接计算成分作为泄漏输入而声称预测能力。未来预测只能使用起报时刻可获得的信息；在生态响应预测中未来 EVI/GPP/QA 等不能进入特征。不同任务单独评估，Bi-GRU 双向重建与未来预测不混为一谈。

对当前数据可以利用流式 Parquet、按年/网格分区、列裁剪、预计算共享水文事件、并行 CPU/GPU 任务和可恢复缓存。优先做有代表性的真实小规模探索，再对候选开展全国验证；不得仅依赖方便地区。允许充分使用实际空闲的 4 卡 A6000，优先独立实验并发或合适的分布式训练，不限制为原先单卡；避免影响已有任务、内存/磁盘耗尽或重复读写。不要在没有运行证据时声称实验完成。

## 6. 必须遵守的科学约束

- 水文干旱发生/结束不等于植被受损/恢复。EVI 是绿度代理，GPP 是产品估算的总初级生产力，不是地面生理测量；MODIS GPP 计算依赖气象和植被输入，尤其在分析气温/VPD 关系时警惕算法耦合。两指标一致也不是完全独立证据。
- 冻结 QA、有效面积及时间支持不可放宽以制造显著性。使用实际合成期及 EVI 观测日期范围，避免把八天合成当成每日独立观测；对缺失、未恢复、窗口终止和重复事件显式处理。采用联合有效面积做 EVI/GPP 对照时报告覆盖及筛选偏差；无观测不等于零损失。
- CVP 使用严格早于观测年的地图；1990 年没有更早地图，不伪造身份。保留地图切换、历史稳定性、森林组成与面积支持，不使用未来森林图反向筛选历史样本。不得使用 2021–2025 Hansen 损失或 `post_2020_loss_area_m2` 预测、控制或筛选历史样本。火灾缺测不等于未发生；事后扰动可能是干旱结果，不能默认作为处理前混杂变量。
- SIF 是网格级混合观测，不能拆为两类独立森林信号；2018 年 1–4 月缺测和 2020 最后合成期边界限制保留。2014 年 GPP 同版本不同渠道的差异做单独敏感性检查。固定坐标分区不是母论文气候区。
- 同一网格同一事件配对降低共同气候差异，但不能排除亚网格气候、地形、树种、林龄、管理和土壤差异。匹配后检查共同支持、SMD 和样本流失，明确目标总体；不能通过控制干旱后的植被变量把中介/碰撞变量当作混杂因素。没有可辩护的因果识别假设时仅报告条件关联或模型情景；DML、因果森林、SHAP 或匹配都不能自动建立因果识别。
- 无需强制获得显著结果。报告效应大小、绝对/相对定义、区间、样本覆盖、空间依赖和多重比较；保留无效、反向、不稳定或不可估计结果。不能从事后选择的最优分组直接声称新规律。区分观测发现、模型现象、领域解释假说和因果结论。

## 7. 参考文献及方法探索入口

以下是已检索的起始文献，不要求全部复现，允许自行检索更新。查阅其正文/代码与适用假设，记录实际阅读范围、可迁移部分及数据不满足的部分。

| 环节 | 论文及链接 | 借鉴目标 |
|---|---|---|
| A | Yuan et al. (2019), *Anthropogenic shift towards higher risk of flash drought over China*, Nature Communications. https://doi.org/10.1038/s41467-019-12692-7 | 干旱事件定义和强化速度 |
| A/D | Yuan et al. (2023), *A global transition to flash droughts under climate change*, Science. https://doi.org/10.1126/science.abn6301 | 速度作为独立于频率/强度的研究维度 |
| B/D | O & Park (2024), *Global ecosystem responses to flash droughts are modulated by background climate and vegetation conditions*, Communications Earth & Environment. https://doi.org/10.1038/s43247-024-01247-4 | 多指标事件轨迹、生态压力发生时间及气候背景异质性 |
| B/C | Zhong et al. (2021), *Higher Sensitivity of Planted Forests' Productivity Than Natural Forests to Droughts in China*, JGR: Biogeosciences. https://doi.org/10.1029/2021JG006306 | 两类森林的响应比较和环境控制 |
| B/C/E | Ma et al. (2025), *Planted Forests in China Have Higher Drought Risk Than Natural Forests*, Global Change Biology. https://doi.org/10.1111/gcb.70055 | 抵抗力与恢复能力分开评价，最近邻领域参照 |
| B/D | Pang et al. (2025), *Flash droughts threaten global managed forests*, Nature Communications. https://doi.org/10.1038/s41467-025-66021-2 | 经营林/完整森林骤旱响应及可解释分析；经营林不等于人工林 |
| E | Jiao et al. (2021), *Patterns of post-drought recovery are strongly influenced by drought duration, frequency, post-drought wetness, and bioclimatic setting*, Global Change Biology. https://doi.org/10.1111/gcb.15788 | 恢复、事件间隔、后续环境和删失 |
| E | Anderegg et al. (2015), *Pervasive drought legacies in forest ecosystems and their implications for carbon cycle models*, Science. https://doi.org/10.1126/science.aab1833 | 干旱历史及滞后效应；原树轮指标不能直接等同 EVI/GPP |
| C/D/G | Liu et al. (2020), *Soil moisture dominates dryness stress on ecosystem production globally*, Nature Communications. https://doi.org/10.1038/s41467-020-18631-1 | 土壤湿度和 VPD 的耦合与区分；阅读后续争论，不预设其结论 |
| C/G | Chernozhukov et al. (2018), *Double/debiased machine learning for treatment and structural parameters*, The Econometrics Journal. https://doi.org/10.1111/ectj.12097 | 正交化、交叉拟合、环境控制；需要识别假设 |
| D/G | Athey et al. (2019), *Generalized Random Forests*, Annals of Statistics. https://doi.org/10.1214/18-AOS1709 | 条件关系和异质性估计；因果解释须额外假设 |
| F | Nie et al. (2023), *A Time Series is Worth 64 Words: Long-term Forecasting with Transformers*, ICLR. https://github.com/yuqinie98/PatchTST | 时序 patch 表示；仅为可选时序基线，需适配外生变量 |
| G | Trok et al. (2024), *Machine learning-based extreme event attribution*, Science Advances. https://doi.org/10.1126/sciadv.adl3242 | 代理模型条件情景及极端事件归因范式 |
| G | Lundberg & Lee (2017), *A Unified Approach to Interpreting Model Predictions*, NeurIPS. https://proceedings.neurips.cc/paper_files/paper/2017/hash/8a20a8621978632d76c43dfd28b67767-Abstract.html | 特征归因；模型解释不等于生态机制 |
| H | Roberts et al. (2017), *Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure*, Ecography. https://doi.org/10.1111/ecog.02881 | 生态数据的空间/时间依赖与分块验证 |

优先阅读母论文、O & Park 2024、Ma 2025、Pang 2025、Jiao 2021 和 Roberts 2017；其他文献按实际探索需要查阅。不要为了套用顶会模型而改变科学问题。

## 8. 实验记录与交付

实际编写代码、运行真实实验并分析结果，而不是只给实验计划。将新任务代码和输出放在独立的实验根目录，不修改冻结数据或覆盖旧实验。每个实验保留数据版本、输入字段和样本清单、代码版本、配置、seed、日期、运行命令、日志、模型和必要中间结果；对失败、阻塞、样本不支持和未执行项如实标注。

建议交付以下机器可读结果和中文报告（允许沿用现有项目规范调整路径）：

- `reports/data_readiness_and_cohorts.md`：数据核查、队列支持、原论文可比性和主要限制。
- `reports/seed_paper_adapted_replication.md`：可复现的原文统计与差异、没有复现的模块及原因。
- `reports/experiment_log.md`、`tables/experiment_registry.csv`：所有尝试、预期、实际结果、负结果、资源和协议变更。
- `tables/hydro_events.parquet`、`tables/ecological_response_events.parquet`：唯一水文事件及生态响应（或等价分区索引）；保留拒绝、QA、删失、观测支持和指标口径。
- `tables/finding_registry.csv`：候选现象 ID、科学问题、目标变量、比较总体、样本/独立块数、效应量与区间、探索/确认状态、可能的替代解释、敏感性、可复现命令、下一步最有区分力的实验。
- `reports/autoresearch_report.md`：本轮真实发现、无效或不稳定现象、哪些方向值得进一步投入、为何值得/不值得、模型性能（若使用）、当前证据边界、尚未解决的问题以及下一轮验证协议。候选发现最多重点展示几项最有证据价值的结果，但保留完整发现登记表，包括零结果；不把探索性结果包装成已确立创新。
- 实际结果对应图表及生成脚本：事件复合、效应量、连续关系、空间支持与缺失等按需要输出，避免只给不可追溯图片。

本轮结束不要求找出一篇论文的最终创新点。要求给出能够指导下一步科研决策的真实结果，包括发现不成立的情况；允许明确得出“现有证据不足，暂时没有值得升格为主线的现象”。

**在固定数据与科学诚实约束下，充分发挥自主实验能力，开放探索科学问题空间及计算求解空间；以真实证据决定研究方向，而不是以预设论文故事决定结果。**
