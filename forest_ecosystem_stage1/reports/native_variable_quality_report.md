# 原生变量质量审计

更新：2026-12-05T15:47:35.693877+00:00。这里只核查数值与 QA，不识别生态异常。

ERA5 原始七变量逐区记录数、缺测、极值及负值数量见 era5_original_variable_quality.csv。累计型变量共 0 个负值记录，全部按源保留，未裁零或擅自纠正。发布方说明 GRIB 打包可能导致降水/累计量出现负值或偏高值；这些值需在后续用途确定后单独制定处理规则：[GEE ERA5-Land 说明](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR)。

MODIS 每个实际读取窗口的原生像元总数、各拒绝原因及最终有效数在 native_pixel_quality_counts.csv，分区汇总在 native_pixel_quality_summary.csv。拒绝原因可以重叠，不能相加当作总拒绝像元。窗口像元计数包含森林目标之外的周边像元；森林面积有效率另见 aggregation_quality_statistics.csv。EVI 越过 -1/+1 的有限值仅记录，不裁切。
