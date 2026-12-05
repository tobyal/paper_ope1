# 森林空间获取规划

更新时间：2026-12-05T15:51:14.972983+00:00

选择东南和东北两区域，各 5×5 个相邻 ERA5 原生网格，合计 50。选择依据是预先指定地理域内 CVP 多期真实映射森林面积，未使用 EVI/GPP 响应、云量或结果筛选区域。区域坐标、稳定 grid_id 见 pilot_regions.json。

七期逐网格人工/天然/未知面积与明确分母在 forest_spatial_index.parquet，共 350 个 grid-map-year 记录。获取候选历史并集 63,131 格，中心确有森林的格子至少 50,238；该并集仅用于获取规划，不能用 2020 分类定义 2003 年森林身份。正式聚合用逐期精确面积交叠，保持原始 CVP 1 km 信息尺度。

分类坐标转换与边界收敛、中心近似误差分别在 spatial_boundary_convergence.csv 和 forest_center_approximation_validation.csv。
