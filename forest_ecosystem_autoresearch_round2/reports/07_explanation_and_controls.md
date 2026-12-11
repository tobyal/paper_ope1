# G 解释、情景和负对照


本环节已核验 **23/23** 项。 先检查联合训练支持、原条件重复推理和供体时点。两类模型共享接受与拒绝记录。CF3 限定同网格真实可配对林型，拒绝简单更换林型标签的解释。

| 情景 | 判定 | 数量 | 
| --- | --- | --- | 
| CF0 | accepted_both | 4,501 | 
| CF1 | accepted_both | 3,934 | 
| CF1 | modified_sequence_outside_support | 31 | 
| CF1 | no_donor_with_requested_profile | 4 | 
| CF1 | query_outside_training_support | 371 | 
| CF1 | tree_support_distance | 161 | 
| CF2 | accepted_both | 3,139 | 
| CF2 | modified_sequence_outside_support | 135 | 
| CF2 | no_donor_with_requested_profile | 582 | 
| CF2 | query_outside_training_support | 371 | 
| CF2 | tree_support_distance | 274 | 
| CF3 | accepted_both | 1,446 | 
| CF3 | no_observed_dual_forest_support | 2,508 | 
| CF3 | query_outside_training_support | 371 | 
| CF3 | tree_support_distance | 176 | 
| CF4 | accepted_both | 3,928 | 
| CF4 | modified_sequence_outside_support | 20 | 
| CF4 | no_donor_with_requested_profile | 14 | 

观测部分用跨网格及同网格交叉拟合。模型归因和条件响应面报告输入扰动后的预测，依据仍是统计模型。GPP 与温度/VPD 的关联同样可能受 MOD17 算法耦合影响。 [情景覆盖](../tables/scenario_manifest.csv) · [原条件与拒绝台账](../runs/G_resume/tree_and_sequence_scenarios/scenario_manifest.parquet) · [观测与模型反例](../runs/review_round2/observation_model_counterexamples.csv)
