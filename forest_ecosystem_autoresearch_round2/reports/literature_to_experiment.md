# 文献与实验映射

| 对应实验 | 已访问材料 | 实验中的具体取舍 |
| --- | --- | --- |
| A01、A02、C02、F05 | Yang 等期刊文章页和上一轮项目记录 | 比较 FD/SD 暴露与 MPDD。当前输入缺少原文多项林分和土壤水文协变量，比较明确标记为 ERA5-Land 数据边界下的适配。 |
| A02、B02 | O & Park 公开期刊页的事件规则 | 独立规则使用持续下降、首次低位和持续复水边界。新规则与旧规则并列，超出持续期和缺失状态显式保留。 |
| A02、A03 | Yuan 等 2019 的期刊页和上一轮定义审计 | 用实际公历五日段与同季土壤水分百分位，区分强化、低位和连续亏缺。 |
| B05、G04 | NASA MOD17 C6.1 用户指南算法段 | GPP 基于含温度与大气干燥限制的生产力估算。EVI 和混合网格 SIF 用来核对指标依赖性。 |
| E01 | Gasparrini 等 2010 方法摘要及公开软件说明 | 用暴露维与滞后维的联合基底表达非线性滞后关系。 |
| F06、F07、F08 | TCN、PatchTST 官方代码和 GRU-D 方法材料 | 用守时序边界的扩张卷积、patch 序列编码、历史缺失掩码及时间间隔适配多变量森林目标。 |
| F09 | Uni2TS 官方仓库和现有权重 | 核对真实输入表达和模型约束。预训练数据和本研究目标的重叠情况尚未查明。 |

本表记录已用于实现或约束的材料及其当前访问范围，完整逐篇登记随相应实验补充。

- 水文及生态暴露。[Yang 等期刊文章](https://www.sciopen.com/article/10.1016/j.fecs.2026.100462) · [Yuan 等 2019](https://doi.org/10.1038/s41467-019-12692-7) · [O & Park 2024](https://doi.org/10.1038/s43247-024-01247-4)
- 产品与统计方法。[NASA MOD17 C6.1 用户指南](https://www.earthdata.nasa.gov/s3fs-public/2025-04/MOD17_User_Guide_V61.pdf) · [Gasparrini 等 2010](https://doi.org/10.1002/sim.3940)
- 时序方法。[TCN 作者代码](https://github.com/locuslab/TCN) · [PatchTST 作者代码](https://github.com/yuqinie98/PatchTST) · [GRU-D 原文](https://doi.org/10.1038/s41598-018-24271-9) · [Uni2TS 官方仓库](https://github.com/SalesforceAIResearch/uni2ts)

## 林型、恢复和竞争解释

- A03、D 读取 Yuan 等 2023 年公开文摘及作者版本的强化速度对比。连续速度和 FD/SD 分开统计，防止二分类阈值代替暴露变化。该研究的全球趋势和气候归因未作为本项目结果使用。[NOAA 论文记录](https://repository.library.noaa.gov/view/noaa/55154) · [作者版本](https://www.ssec.wisc.edu/~jasono/papers/yuan_science_apr2023.pdf)
- B、C 阅读 Zhong 等的期刊正文中绿度代理、空间比较和林龄敏感性部分。这里采用原生 EVI/GPP 并保留同网格和跨网格队列。合法林龄在冻结数据中没有同等观测支持，作为竞争解释保留。[Zhong 等期刊正文](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2021JG006306)
- B、C、E 阅读 Ma 等摘要及其补充数据目录。区分受旱期异常与复水后恢复，分植被类、环境和干旱历史考察。没有将该文使用的冠层高度、土壤养分或新林龄图加入冻结研究数据。[Ma 等期刊页](https://onlinelibrary.wiley.com/doi/10.1111/gcb.70055)
- B、D 阅读 Pang 等正文有关受管森林分类、绿度响应和热异常的部分。参考其管理、热和持续时间的竞争解释。CVP 的人工／天然标签与该文经营／完整森林语义不同，B、D 的测量结论限定在本项目标签。[Pang 等期刊正文](https://www.nature.com/articles/s41467-025-66021-2)
- B06、E03 阅读 Jiao 等的公开摘要和 Anderegg 等公开论文首页。将旱后湿润条件、持续期、复发间隔和基线分别登记。复水后截尾窗口与跨年树轮生长遗留效应的时长及测量对象不同。规范中 Anderegg 条目所列 DOI 有误，期刊论文首页标为 10.1126/science.aab4097。[Jiao 等期刊页](https://onlinelibrary.wiley.com/doi/10.1111/gcb.15788) · [Anderegg 等作者机构公开稿](https://ecoss.nau.edu/wp-content/uploads/2016/03/Anderegg-et-al-2015-Science.pdf)
- A04、D02、G04 读取 Liu 等公开摘要和方法入口。土壤湿度和大气干燥分别进入合法水文分类与条件关系；对比使用共同支持的 EVI、GPP 和混合 SIF。冻结数据缺乏独立的林型尺度生理验证。[Liu 等原文 PDF](https://www.nature.com/articles/s41467-020-18631-1.pdf)

## 模型、验证与因果边界

- D03、F02 核对 XGBoost 作者稿摘要与方法。用预登记的两种复杂度在合法开发折比较，再在共同留出目标评价。RF 和 XGBoost 提供可计算的非线性条件均值。Athey 等 GRF 的局部加权估计提供异质性分析参考，本轮用实际预先指定的 GAM、随机森林和 XGBoost 作为主要比较。[XGBoost 作者稿](https://arxiv.org/abs/1603.02754) · [GRF 作者稿](https://arxiv.org/abs/1610.01271)
- F04、F06–F08 核对 GRU ACL 论文页、LSTM 索引摘要和 TCN 作者预印本。GRU 和 LSTM 按历史编码与任务合法未来外生量调整，TCN 采用因果扩张卷积，Patch Transformer 和 GRU-D 均记录当前多变量适配语义。[Cho 等](https://aclanthology.org/D14-1179/) · [Hochreiter 与 Schmidhuber](https://pubmed.ncbi.nlm.nih.gov/9377276/) · [Bai 等](https://arxiv.org/abs/1803.01271)
- G01 读取 SHAP 原文公开摘要和 Apley 与 Zhu 作者预印本摘要。树归因在实际留出输入上重算，ALE 在训练样本有支持的局部范围生成，同源或相关输入仍可能分摊贡献。[SHAP 原文](https://proceedings.neurips.cc/paper_files/paper/2017/hash/8a20a8621978632d76c43dfd28b67767-Abstract.html) · [ALE 作者稿](https://arxiv.org/abs/1612.08468)
- G02 核对 Chernozhukov 等公开工作论文的正交得分和交叉拟合。按组划分 nuisance 拟合，保留同网格与跨网格的不同估计总体。交换性、干扰及林分历史仍缺外部约束。[DML 作者工作论文](https://www.nber.org/system/files/working_papers/w23564/w23564.pdf)
- G03 核对 Trok 等书目与公开研究摘要入口。情景推理要求完整合法供体、已观测属性组合和联合支持。推理对象限于模型对输入替换的敏感性。[作者组出版物页](https://fdavenport.github.io/publications/) · [论文来源](https://doi.org/10.1126/sciadv.adl3242)
- H03 阅读 Roberts 等公开作者稿中空间／时间依赖和分块部分。开发及迁移切分采用网格块，2° 与 4° 区间给出块数；空间区间与逐年检验保留不同统计含义。[Roberts 等公开稿](https://www.biom.uni-freiburg.de/mitarbeiter/dormann/roberts-et-al-2017-ecography.pdf/at_download/file)
