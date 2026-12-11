"""Expand the supplied experiment specification without claiming execution."""
import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml
from src.common import CFG, CONFIG_PATH, ROOT, now, read_json, save_json, sha

SPEC = ROOT / "Forest_Ecosystems_AutoResearch_Round2_Full_Experiment.md"
FIELDS = ["experiment_id","subtask_id","state","started_utc","finished_utc","command",
          "data_sha256","config_sha256","code_sha256","eligible_targets","model_path",
          "log_path","result_path","reason","recovery_attempt"]

COMPARISONS = {
 "P0": ["prior_files_hashes", "prior_17_tests", "independent_20_source_recomputations"],
 "P1": ["provenance_embargo", "temporal_development_2", "spatial_development_3", "inject_future_leakage_tests"],
 "P2": ["V1_HYDRO", "V2_EVENT", "V3_PANEL", "V4_PAIR", "national_cohort_and_short_event_support"],
 "P3": ["schema_units_keys", "cache_and_resume", "stratified_real_pilot"],
 "A01": ["paper_differences", "independent_boundary_check", "primary_and_historical_reference", "national_regions"],
 "A02": ["r01", "r04_subset", "independent_segmentation", "speed_4_5_6", "event_overlap_and_migration"],
 "A03": ["layer1", "layer2", "layer3", "rootzone", "shallow_0_28cm", "continuous_exposure_cross_layer"],
 "A04": ["soil_vpd", "soil_heat", "rain_vpd", "four_quadrants", "p80_sensitivity"],
 "A05": ["water_30_90_180_365", "previous_events", "prior_fire_loss", "repeated_events"],
 "A06": ["dual_grid", "dominant_80_70", "area_weight", "background_standardized"],
 "B01": ["median", "mean", "harmonic", "dry_reference_exclusion", "common_vs_natural_coverage"],
 "B02": ["onset_64_days", "first_low_64_days", "rewetting_64_days", "phase_trajectories", "fixed_vs_available_cohort"],
 "B03": ["window_8", "window_16", "window_32", "window_64", "one_vs_two_periods", "gpp_observed_integral"],
 "B04": ["full_individual_panel", "paired_panel", "history_1_2_4_8", "event_vs_non_event"],
 "B05": ["evi_gpp_common_native_support", "paired_metric_difference", "lagged_peak_direction", "sif_grid_support_and_comparison"],
 "B06": ["interval_recovery", "post_16_32_64", "right_censor_bounds", "repeat_drought"],
 "C01": ["event_pair", "calendar_pair", "equal_grid_vs_area", "selection"],
 "C02": ["knn_1", "knn_5", "dominance_sensitivity", "smd_support_ess"],
 "C03": ["paired_time_fe", "grid_forest_season_fe", "regional_partial_pooling"],
 "C04": ["logit_propensity_overlap", "tree_propensity_overlap", "balance_and_effect"],
 "D01": ["quantile_bins", "splines", "gam", "individual_and_paired_metrics"],
 "D02": ["forest_exposure_interactions", "weather_exposure_interactions", "history_and_context_interactions", "joint_support"],
 "D03": ["event_rf_xgb", "panel_rf_xgb", "conditional_means", "holdout_residuals"],
 "D04": ["seven_regions", "season_background", "terrain_area_cover_stability", "leave_region_out"],
 "D05": ["candidates_and_counterexamples"],
 "E01": ["linear_dlm", "nonlinear_crossbasis", "evi_gpp_pair_lag_0_16"],
 "E02": ["water_history_30_90_180_365", "eco_4_12_24_46", "gam_xgb_history",
         "gru_history", "tcn_history", "legal_shuffle"],
 "E03": ["interval_30_90_180", "matched_current_dose", "prior_state_and_disturbance"],
 "E04": ["development_validation", "previously_opened_transfer", "model_vs_observation"],
 "F01": ["T1_R04_mean_ridge_quadratic","T2_zero_persistence_ridge","T3_zero_persistence_ridge","T4_climatology_ridge"],
 "F02": ["T1_GAM","T1_RF","T1_XGB","T2_GAM","T2_RF","T2_XGB","T3_XGB","T4_XGB"],
 "F03": ["T1_MLP","T2_MLP","T3_MLP"],
 "F04": ["T2_GRU","T2_LSTM","T3_GRU","T3_LSTM"],
 "F05": ["T2_BiGRU_Attention","T4_BiGRU_Attention"],
 "F06": ["T2_TCN","T3_TCN"],
 "F07": ["T2_Patch_Transformer","T3_Patch_Transformer"],
 "F08": ["T2_GRU_fill","T2_GRU_mask","T2_GRUD","T2_single_vs_multi","T2_independent_vs_joint",
         "T3_GRU_fill","T3_GRU_mask","T3_GRUD"],
 "F09": ["T2_random_knn_eco_K5_K20","T3_random_knn_eco_K5_K20","Moirai_legal_interface_and_real_inference"],
 "G01": ["tree_feature_groups","temporal_feature_groups","tree_shap","main_ale","two_bivariate_ale","temporal_occlusion"],
 "G02": ["crossfit_cross_grid","crossfit_same_grid","scientific_identifiability"],
 "G03": ["tree_and_temporal_support","CF0","CF1","CF2","CF3","CF4"],
 "G04": ["quiet_year_extension","pre_placebo","same_type_donor","history_shuffle","remove_coordinates","product_coupling"],
 "G05": ["observed_model_consistency","counterexample_registry"],
 "H01": ["no_2014","joint_native_qa","area_weight","stable_identity","prior_disturbance","one_vs_two"],
 "H02": ["definitions","fixed_historical","depth","four_windows","three_baselines","history","representative_refits"],
 "H03": ["all_development_and_transfer","space_calibration","block_2_and_4","year_region_leave_out","family_multiplicity"],
 "H04": ["embargo_evidence","candidate_preregistration_or_no_candidate","single_confirm_or_documented_replacement"],
 "H05": ["evidence_grades","max_5_candidates","full_matrix_review"],
}
VIEW_INPUTS = {"P": ["Stage1C","Round1"], "A": ["V1_HYDRO"], "B": ["V1_HYDRO","V2_EVENT","V3_PANEL","V4_PAIR"],
 "C":["V2_EVENT","V3_PANEL","V4_PAIR"], "D":["V2_EVENT","V3_PANEL","V4_PAIR"],
 "E":["V1_HYDRO","V2_EVENT","V3_PANEL","V4_PAIR"], "F":["V1_HYDRO","V2_EVENT","V3_PANEL","V4_PAIR"],
 "G":["F_models","C_cohorts","V1_HYDRO","V2_EVENT","V3_PANEL","V4_PAIR"], "H":["A–G evidence","registered splits"]}
DEPENDENCIES = {"P0": [], "P1":["P0"], "P2":["P0","P1"], "P3":["P0","P1","P2"]}


def tasks():
    text=SPEC.read_text(encoding="utf-8-sig")
    heads=list(re.finditer(r"(?m)^### (?:\d+\.\d+ )?(P[0-3]|[A-H]0[1-9])(?:[ \t—-]+)([^\n]+)",text))
    descriptions={}
    for m in heads:
        stop=re.search(r"(?m)^#{2,3} ",text[m.end():])
        body=text[m.end():m.end()+stop.start()] if stop else text[m.end():]
        descriptions[m[1]]=(m[2].strip(),body.strip())
    # F01–F09 are presented as labeled paragraphs inside a matrix section.
    for m in re.finditer(r"(?m)^F(0[1-9])：([^\n]+)",text):
        descriptions["F"+m[1]]=("模型 "+m[1],m[2].strip())
    assert set(descriptions)==set(COMPARISONS), (set(COMPARISONS)-set(descriptions),set(descriptions)-set(COMPARISONS))
    entries=[]
    for code,program in COMPARISONS.items():
        family=code[0]
        depends=DEPENDENCIES.get(code,
            ["P1","P2.V1_HYDRO"] if family=="A" else
            ["P1","P2.V1_HYDRO","P2.V3_PANEL","P2.V4_PAIR"] if family=="B" else
            ["P2","A","B"] if family in "CDEF" else ["C","D","E","F"] if family=="G" else ["A–G evidence"])
        title,method=descriptions[code]
        entries.append({"id":code,"title":title,"inputs":VIEW_INPUTS[family],"depends_on":depends,
          "split":{"development":CFG["splits"]["temporal_development"],"spatial_folds":3,
                   "opened_transfer":CFG["splits"]["opened_transfer_roles"],"embargoed_ecology":[2015,2016]},
          "method_and_acceptance":method,
          "subtasks":[{"id":sub,"command":f"python scripts/run.py {code} --subtask {sub}",
             "outputs":f"runs/{code}/{sub}/","acceptance":"Real non-empty evidence, provenance, and task-specific proof"} for sub in program]})
    return entries


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--git-head",required=True)
    arg=parser.parse_args()
    entries=tasks()
    matrix={"protocol_id":CFG["protocol_id"],"specification_sha256":sha(SPEC),"config_sha256":sha(CONFIG_PATH),
            "git_remote_main_at_start":arg.git_head,"major_tasks":len(entries),
            "subtasks":sum(len(a["subtasks"]) for a in entries),"tasks":entries}
    p=ROOT/"experiment_matrix.yaml"
    content=yaml.safe_dump(matrix,sort_keys=False,allow_unicode=True)
    if p.exists():
        assert p.read_text(encoding="utf-8")==content, "Registered matrix changed; add a separate amendment."
    else:
        p.write_text(content,encoding="utf-8")
    status=ROOT/"experiment_status.csv"
    if not status.exists():
        with status.open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=FIELDS)
            w.writeheader()
            for a in entries:
                for sub in a["subtasks"]:
                    w.writerow(dict(experiment_id=a["id"],subtask_id=sub["id"],state="PENDING",
                          command=sub["command"],config_sha256=matrix["config_sha256"]))
    r=ROOT/"registration.json"
    if not r.exists():
        save_json(r,{"utc":now(),"matrix_sha256":sha(p),"specification_sha256":matrix["specification_sha256"],
                     "code_base":arg.git_head,"status":"REGISTERED_BEFORE_NEW_ECOLOGICAL_TARGETS"})
    print("ROUND2_REGISTERED",matrix["major_tasks"],matrix["subtasks"],sha(p),flush=True)


if __name__=="__main__":
    main()
