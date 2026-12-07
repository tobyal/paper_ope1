# D2 全国气象源质量审计

审计 UTC：2026-12-06T08:59:08.923144+00:00。D2 的处理日历完整；这不代表全部 Stage 1C 已经就绪。

- 31,837 个网格 × 14,610 天：465,138,570 条记录；未处理记录为 0。
- 七个原始变量全部存在：464,422,680 条。
- 49 个网格存在源字段缺失，其中 49 个网格在 1981–2020 年没有一天具备完整七变量。
- 保留的负 VPD 记录：1,317；保留的负降水记录：0；土壤水分超出 0–1 的记录：0。

各原始及派生字段的缺失条数：

temperature_2m                           715890
dewpoint_temperature_2m                  715890
total_precipitation_sum                  715890
surface_solar_radiation_downwards_sum    650965
volumetric_soil_water_layer_1            715890
volumetric_soil_water_layer_2            715890
volumetric_soil_water_layer_3            715890
temperature_c                            715890
precipitation_mm                         715890
solar_radiation_mj                       650965
vpd_kpa                                  715890
rootzone_soil_moisture                   715890

源字段完整仅表示原始值存在，不等同于物理合理性或后续分析可用性。负 VPD 保留原值，并在质量审计中单独计数；日均温度和露点计算 VPD 具有近似性。本阶段不推断异常原因、不补值、不改变研究范围。需要完整气象历史的后续联合分析必须显式处理这些限制。

JSON 附件保存逐数据分区的文件 SHA-256、验收证据 SHA-256 和逐年覆盖文件 SHA-256。
