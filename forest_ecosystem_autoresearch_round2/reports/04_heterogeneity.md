# D 异质性和响应曲线


本环节已核验 **17/17** 项。 事件和面板采用实际连续暴露、样条与加性模型，比较随机森林及 XGBoost。相同时空测试角色带有可复核的真实标签与误差。森林类型的交互项使用独立的拟合系数和可比暴露分箱，低支持的分层保留覆盖说明。

| 任务 | 终点 | 交互 | 系数 | 共同支持箱 | 
| --- | --- | --- | --- | --- | 
| event | evi | is_planted__water | -9.4171e-06 | 3 | 
| event | evi | is_planted__speed | -4.481e-05 | 5 | 
| event | evi | is_planted__duration | -3.3172e-06 | 5 | 
| event | gpp | is_planted__water | 1.2278e-06 | 3 | 
| event | gpp | is_planted__speed | 1.3932e-06 | 5 | 
| event | gpp | is_planted__duration | 1.8108e-07 | 5 | 
| panel | evi | is_planted__water | 4.4459e-05 | 5 | 
| panel | gpp | is_planted__water | -2.8578e-07 | 5 | 

| 任务 | 终点 | 检验 | 模型 | MAE | 网格 | 2° 块 | 
| --- | --- | --- | --- | --- | --- | --- | 
| event | evi | temporal | rf14 | 0.015876 | 4,908 | 112 | 
| event | evi | temporal | xgb3 | 0.015963 | 4,908 | 112 | 
| event | evi | spatial | rf14 | 0.014418 | 1,751 | 30 | 
| event | evi | spatial | xgb3 | 0.014459 | 1,751 | 30 | 
| event | evi | joint | rf14 | 0.015542 | 1,438 | 28 | 
| event | evi | joint | xgb3 | 0.015542 | 1,438 | 28 | 
| event | gpp | temporal | rf8 | 0.00023081 | 7,093 | 119 | 
| event | gpp | temporal | xgb6 | 0.00023133 | 7,093 | 119 | 

[响应曲线](../tables/response_curves.csv) · [森林交互](../runs/review_round2/forest_interaction_terms.csv) · [条件残差](../runs/review_round2/tree_residual_by_region.csv)
