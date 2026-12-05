# 聚合质量审计

更新：2026-12-05T15:51:14.972983+00:00

| dataset | region | forest_type | grid_dates | positive_target_grid_dates | zero_target_grid_dates | valid_grid_dates | sufficient_area_grid_dates | valid_area_fraction | first_date | last_date |
|---|---|---|---|---|---|---|---|---|---|---|
| D3 | southeast | natural | 20700 | 20700 | 0 | 14224 | 9525 | 0.452151 | 2003-01-01 | 2020-12-26 |
| D3 | southeast | planted | 20700 | 19228 | 1472 | 13029 | 9334 | 0.4821 | 2003-01-01 | 2020-12-26 |
| D3 | northeast | natural | 20700 | 20700 | 0 | 12700 | 7989 | 0.392279 | 2003-01-01 | 2020-12-26 |
| D3 | northeast | planted | 20700 | 1058 | 19642 | 377 | 314 | 0.309925 | 2003-01-01 | 2020-12-26 |
| D4 | southeast | natural | 20700 | 20700 | 0 | 18104 | 12115 | 0.541851 | 2003-01-01 | 2020-12-26 |
| D4 | southeast | planted | 20700 | 19228 | 1472 | 16451 | 11738 | 0.589678 | 2003-01-01 | 2020-12-26 |
| D4 | northeast | natural | 20700 | 20700 | 0 | 19790 | 10763 | 0.544098 | 2003-01-01 | 2020-12-26 |
| D4 | northeast | planted | 20700 | 1058 | 19642 | 815 | 473 | 0.450924 | 2003-01-01 | 2020-12-26 |

“有效比例”是当前已处理 grid-date 的有效森林面积总和 / 对应参考森林目标面积总和。50% 为预先写入配置的充分面积报告阈值；低覆盖及零有效观测行仍保留，不删除，不补值，不把缺测当零。当前日期范围见表，不外推长期质量或生态响应。零目标面积表示该参考地图未在该格网映射此森林类型，不应归因于遥感 QA；positive_target_grid_dates 与 zero_target_grid_dates 分别统计。尤其东北人工林分组很稀疏，50 个网格不等于 50 个可用人工林样本。

森林身份只有 CVP 1 km 精度。网格中心与原点来自 GEE 已核验的 ERA5-Land 原生变换 [0.1,0,-180.05,0,-0.1,90.05]。分类地图原点不同，使用逐期地理多边形交叠，不按数组直接堆叠，不用双线性分类插值。面积在原始 CVP 等面积 CRS 中计算；CVP Krasovsky 基准未给出精确到 WGS84 的区域转换参数，这一定位不确定性保留，不能声称 500 m 森林身份精度。

每个网格的森林类型份额以已映射森林面积为分母；森林覆盖率以整个网格面积为分母。NoData 面积单列为未知，不解释为非森林。地图年份严格早于观测年份，2003–2005 用 2000，2006–2010 用 2005，2011–2015 用 2010，2016–2020 用 2015。

pilot_valid_area_calendar.png 展示按产品、地区、森林类型的观测面积质量日历；这不是生态响应图。native_variable_quality_report.md 列出原生变量与各类拒绝计数。

spatial_boundary_convergence.csv 保存两地边界加密收敛检查；forest_center_approximation_validation.csv 显示中心分配的规划误差。中心分配只用于候选排序/全国规模上下界，正式试验区域使用面积交叠。

官方规则：[MOD09 C6.1 指南](https://modis-land.gsfc.nasa.gov/pdf/MOD09__C61_UserGuide_v1.6.pdf)，[MOD17 C6.1 文件规范](https://ladsweb.modaps.eosdis.nasa.gov/filespec/MODIS/61/MOD17A2H)。GPP 包含源产品的 LAI/FPAR 缺测输入填补，是模型估计而非直接光合作用测量。
