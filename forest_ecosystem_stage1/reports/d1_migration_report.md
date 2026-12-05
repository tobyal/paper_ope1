# D1 正式迁移报告

更新：2026-12-05T12:32:07.094130+00:00。旧 D1 的 31 个年度归档及原始侧车不修改、不删除，原数据仅以 D1_legacy/DEPRECATED 保留，原因 CLASS_MAPPING_UNVERIFIED，不再进入 active D1 统计或自动下载。

新 D1 为 CVP v1.0 的公开 1 km 产品，七期原始栅格全部重新读取，SHA-256 与历史记录一致。两个 ZIP 的 SHA-256 与给定值一致，ZIP 全成员 CRC 通过。原说明文档 SHA-256 为 `5fe9601d0e0408201b35020c985a88f35bdf457a9a6dda26a09ea81876a7d0f9`，重新读取的分类表明确 2=天然林、33=人工林。NoData=-128 保留为未知/未映射，不能解释为已确认非森林。

原生七期文件按原字节复制复用至 `data/raw/forest_type_cvp/`；不联网重复下载，不更改原项目文件。面积按原生等面积投影像元行列式计算。逐年 SHA、CRS、Affine、Bounds、尺寸、类别计数与面积见 `D1_cvp_inventory.csv`。1990—2010 为 4815×4045，2015 为 7466×4812，2020 为 6545×4276；不同原点和范围不能按数组索引堆叠比较。

[官方发布页](https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a)标注 CC BY-NC 4.0；本轮仅本地处理，不上传 CVP 原始数据或私有云资产。文档段落与表格通过原 DOCX/OOXML 核验；捆绑运行时缺少 LibreOffice，页面渲染未完成，未声称做过视觉验证。

旧阶段报告与元数据完整快照位于 `reports/history/stage1a_ee594c2/` 和 `data/metadata/history/stage1a_ee594c2/`。历史七期森林并集后续只用于下载规划，不生成虚假逐年身份。
