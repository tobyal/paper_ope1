# 数据质量与交付核验

核验时间（UTC）：2026-12-05T11:17:18.589117+00:00。仅检查真实已完成文件，不将计划任务或 .part 文件计为数据。

源文件/原生窗口：83；SHA-256 及发布方校验和重新计算；错误项：0。

|数据|已核验文件数|
|---|---:|
|D1|31|
|D2|1|
|D3|24|
|D4|8|
|D5|1|
|D6|4|
|D7|1|
|D8|8|
|D9|2|
|D10|3|

逐文件证据见 `project_validation.json`；压缩包全成员 CRC 证据见 `PF_*.7z.integrity.log`。该核验不将每个年度压缩包误称为所有内部栅格均已完成语义检查。

2020 年 D1 的 3,516 个栅格头见 `data/metadata/D1_2020_native_tile_inventory.csv`，原始类别仍为待定；不生成 PF/NF 掩膜。

原生像元与质量字段见 `native_sample_quality.csv`、`gee_native_value_crosscheck.json`；SIF 原生时间和缺失覆盖见 `sif_native_coverage.csv`。CAFA 2019 V2.0 的年龄定义可用，但其他指定年度 V2.0 未取得。

数据版本、单位、scale、offset、NoData、分类来源与许可情况见 `docs/product_semantics.md`、`data/metadata/variable_registry.yaml`、原始源元数据及逐文件侧车。

**全国 D1—D4 数据处理尚未就绪。** 文件完整性通过不消除 D1 类别语义缺口，也不把 D2/D3/D4 的小样本扩充为完整时空数据。
