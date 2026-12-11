# F 真实模型与公平基准


本环节已核验 **36/36** 项。 T1 比较事件终点。T2 使用已发生的天气重建生态，T3 仅用起报日前输入和合法日历做提前预测。T4 使用水文风险代理目标，排除用于构造目标的土壤水分标签。统一评估比较使用各项共同支持的物理单位。

| 任务 | 模型 | 同槽终点 | MAE | RMSE | R² | 有效样本 | 
| --- | --- | --- | --- | --- | --- | --- | 
| T2 | bigru_attn | GPP_PF_minus_NF | 0.00025297 | 0.00035894 | 0.6286 | 189,315 | 
| T2 | patch | GPP_PF_minus_NF | 0.00025369 | 0.00035002 | 0.64682 | 189,315 | 
| T2 | tcn | GPP_PF_minus_NF | 0.00027113 | 0.00037308 | 0.59875 | 189,315 | 
| T2 | gam6 | GPP_PF_minus_NF | 0.00028224 | 0.00037636 | 0.59167 | 189,315 | 
| T3 | patch | GPP_PF_minus_NF | 0.00027038 | 0.00037513 | 0.59435 | 189,315 | 
| T3 | gru | GPP_PF_minus_NF | 0.000289 | 0.00040441 | 0.52854 | 189,315 | 
| T3 | grud | GPP_PF_minus_NF | 0.00029233 | 0.00041126 | 0.51243 | 189,315 | 
| T3 | mlp | GPP_PF_minus_NF | 0.00030048 | 0.00042221 | 0.48613 | 189,315 | 

此表是联合迁移中合法局地历史输入的代表性单步差值。全模型、各时间步、等网格和历史森林面积权重、自然覆盖及空间区间均以机器可读表为准。基础模型结果来自真实原始权重推理，预训练重叠无法独立核实。[完整模型指标](../tables/model_metrics.csv) · [消融](../tables/model_ablation.csv) · [逐年和分层误差](../runs/F_stratified/) · [树模型学习曲线](../tables/model_learning_curves.csv) · [训练资源](../tables/model_training_resources.csv)

Moirai 官方权重在 1,025 个实际 T2 开发窗口进行了推理。以下为同样本的单步天然林目标。该子域的早期持久性基线误差较低，结果仍受代表性和预训练重叠未知限制。[Moirai 运行与逐样本输出](../runs/F09/Moirai_legal_interface_and_real_inference/receipt.json) · [模型和基线同样本表](../runs/F09/Moirai_legal_interface_and_real_inference/metrics.csv)

| 目标 | 模型 | 共同样本 | MAE | 
| --- | --- | --- | --- | 
| EVI_NF | moirai | 439 | 0.12047 | 
| EVI_NF | seasonal | 439 | 0.083059 | 
| EVI_NF | persistence | 439 | 0.045254 | 
| GPP_NF | moirai | 606 | 0.0019717 | 
| GPP_NF | seasonal | 606 | 0.0015656 | 
| GPP_NF | persistence | 606 | 0.00093896 |
