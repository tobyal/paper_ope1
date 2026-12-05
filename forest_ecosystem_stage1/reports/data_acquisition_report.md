# 数据获取报告 — Stage 1B

更新（UTC）：2026-12-05T15:48:18.075902+00:00。实际文件目录重新清点，Stage 1A 的固定样本数不作为连续覆盖判据。原始文件数量与体积仅为 raw 库存；结构化分区行数和字节数另外保存在 data_availability.csv。

|数据|状态|原始文件|原始 GiB|
|---|---|---:|---:|
|D1|COMPLETE_VERIFIED|7|0.0067|
|D2|CONTINUOUS_PILOT_VERIFIED|1|0.0000|
|D3|CONTINUOUS_PILOT_VERIFIED|60|0.0012|
|D4|CONTINUOUS_PILOT_VERIFIED|32|0.0004|
|D5|SAMPLE_VERIFIED|1|1.8577|
|D6|CONTINUOUS_PILOT_VERIFIED|4|0.0000|
|D7|SAMPLE_VERIFIED|6|0.0982|
|D8|CONTINUOUS_PILOT_VERIFIED|8|0.0000|
|D9|SAMPLE_VERIFIED|4|0.1597|
|D10|COMPLETE_VERIFIED|3|3.4906|

Active 数据文件共 126 个，原始文件合计 6,028,563,502 字节。另保留 D1_legacy 31 个归档，全部排除在 active D1 完成率之外。

D1 已改用 CVP v1.0：2=天然林，33=人工林，NoData=-128 为未知/未映射；七期独立原生仿射，不进行跨年数组索引堆叠。详见 d1_migration_report.md。

D5 V2.0 和 V4.0 候选必须分开存放及统计，未获正式切换前不混用。D10 原文件复用，2018 年 1—4 月不补全。

连续覆盖须同时通过文件完整性、产品语义、预期日期、原生空间窗口和全部要求变量五项核验；存在文件不等于存在有效科学观测。完整连续状态见 continuous_pilot_report.md。

历史报告和元数据原样保存在 history/stage1a_ee594c2/。当前阶段只做数据建设，不训练、不计算正式干旱或恢复指标。
