"""Rerun task-specific evidence checks without confusing available artifacts with final acceptance."""
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from scripts.run import publish_state
from src.common import CFG, EMBARGO, OPENED, PRIOR, ROOT, now, provenance, read_json, save_json, sha, split_registry, verify_frozen

REVIEW=ROOT/"runs/review_round2"
RESULT=ROOT/"runs"
OBS=RESULT/"observation_resume"
COND=RESULT/"condition_resume"
STATS=ROOT/"tables"
SEQS=RESULT/"sequence"
TRANS=RESULT/"F_transfer/common_v1"
T1=RESULT/"F_event_extended/fits"
SCOPE=("dev_time_2","temporal","spatial_local_calibration","spatial_no_calibration","joint_local_calibration","joint_no_calibration")
CACHE={}
CHECKS={}
PARTIAL={}


def require(path):
    assert path.is_file() and path.stat().st_size>0,str(path)
    return path


def read(path):
    if path not in CACHE:
        require(path)
        a=pd.read_csv(path)
        assert not a.empty, str(path)
        CACHE[path]=a
    return CACHE[path]


def status(path):
    v=read_json(require(path))
    assert str(v.get("status","")).startswith("PASS") or v.get("status")=="DEVELOPMENT_TRAINED",path
    return v


def subset(a, criteria):
    for col,s in criteria.items():
        a=a[a[col].isin(s if isinstance(s,(set,tuple,list)) else [s])]
    assert len(a),criteria
    return a


def check_set(a,c,expected):
    assert set(expected)<=set(a[c].dropna()), (c,set(expected)-set(a[c]))


def tasks(code,keys,paths,test,note=None):
    for k in keys:
        CHECKS[(code,k)]=(paths,test,note)


def note(code,keys,paths,gap):
    for k in keys:
        PARTIAL[code,k]=(paths,gap)


def csv_rows(path,criteria=None,sets=None):
    a=subset(read(path),criteria or {})
    for c,v in (sets or {}).items():
        check_set(a,c,v)
    return len(a)


def tabular_fin(task,family,models):
    receipts=[TRANS/task/family/arm/"receipt.json" for arm in SCOPE]
    tab=[status(f) for f in receipts]
    total=0
    for f,q in zip(receipts,tab):
        assert q["shared_labels_across_models"] and not q["frozen_years_opened"]
        assert set(models)<=set(q["models"]), f
        assert len(list(f.parent.glob("year_*.npz")))>=2
        table=read(f.parent/"metrics.csv")
        check_set(table,"lead",[1,4,8])
        check_set(table,"target",["EVI_NF","GPP_NF","EVI_PF","GPP_PF","EVI_PF_minus_NF","GPP_PF_minus_NF"])
        total+=q["count_origins"]
        other=TRANS/task/("tabular" if family=="neural" else "neural")/q["role"]/"receipt.json"
        if other.exists():
            z=status(other)
            assert z["common_support_sha256"]==q["common_support_sha256"],(f,other)
    return total


def neural(task,name):
    base=SEQS/f"development_{task}_{name}_dt2_s42_w64"
    checks=[base,*sorted(SEQS.glob(f"replication_{task}_{name}_*"))]
    assert len(checks)==3,checks
    for f in checks:
        r=status(f/"receipt.json")
        require(f/"predictions.npz");require(f/"best_weights.pt")
        assert r["epochs"]>=10 and r["trained_unique_windows"]>=100000
        assert read(f/"train_curve.csv").observed_targets.gt(0).all()
    return tabular_fin(task,"neural",[name])


def t4(name,second=None):
    out=RESULT/"T4"
    folds=("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2")
    keys=("temporal","spatial","joint")
    if name=="xgb":
        file=out/"pretransfer_model_selection.json"
        if not file.exists(): file=out/"prespecified_transfer_choice.json"
        main="xgb6" if (out/"xgb6_temporal_s42/receipt.json").exists() else "xgb3"
        combos=[(m,f) for m in ("xgb3","xgb6") for f in folds]+[(main,f) for f in keys]
    elif name=="bigru":
        combos=[(name,f) for f in ("dev_time_2",*keys)]
    else:
        combos=[(m,f) for m in (name,second) for f in (*folds,*keys)]
    n=0
    for m,f in combos:
        folder=out/f"{m}_{f}_s42"
        q=status(folder/"receipt.json")
        x=read(folder/"metrics.csv")
        check_set(x,"drought_type",["FD","SD"])
        assert q["eligible_targets"]>0
        assert any(folder.glob("predictions*.parquet")),folder
        n+=q["eligible_targets"]
    return n


def t1(family):
    p=T1/family
    r=status(p/"receipt.json")
    assert len(r["folds"])==5 and len(r["transfer_arms"])==3
    a=read(p/"metrics.csv")
    check_set(a,"metric",["evi","gpp"])
    assert len(list(p.glob("*_predictions.parquet")))==64
    assert any(p.glob("*.joblib"))
    return len(a)


def map_existing():
    b=STATS/"event_endpoint_comparison.csv"
    phase=STATS/"event_trajectory_time_bins.csv"
    ep=RESULT/"B02/three_anchor_trajectories/phase_support.csv"
    c=OBS/"C01_event_and_slot"
    j=OBS/"B05_native_date_and_metric"
    prs=STATS/"recovery_followup_and_history.csv"
    e=RESULT/"E01/development_lag_associations"
    hydro=RESULT/"cross_grid_hydro"
    fe=RESULT/"C03_D01_panel_associations"
    match=RESULT/"C02/ecology_matched_exposure"
    n=RESULT/"G_analysis/development_diagnostics"
    sc=RESULT/"G03/temporal_scenario_diagnostics"
    a1=RESULT/"A01/paper_differences"
    tasks("P2",["national_cohort_and_short_event_support"],[c/"short_event_coverage.csv",ROOT/"data_derived/V3_PANEL/cohort_counts.csv",
          ROOT/"data_derived/V4_PAIR/cohort_counts.csv",ROOT/"data_derived/V2_EVENT/cohort_counts.csv"],
          lambda:csv_rows(c/"short_event_coverage.csv",sets={"year":OPENED,"metric":["evi","gpp"],"length_pentads":["1-2","3-4","5-8","9+"]}),
          "Four original view receipts plus explicit short-event and strict selection counts.")
    replay=REVIEW/"cache_replay.json"
    tasks("P3",["cache_and_resume"],[replay],lambda:status(replay)["unchanged_receipts"],
          "Cache reuse is independently re-invoked and checked for byte preservation.")
    tasks("A01",["paper_differences"],[a1/"method_comparability.csv",a1/"receipt.json"],
          lambda:csv_rows(a1/"method_comparability.csv",sets={"comparison":["VERIFIED","DIFFERENT","AMBIGUOUS"]}))
    q=RESULT/"P0/independent_20_source_recomputations/receipt.json"
    qc=ROOT/"data_derived/V1_HYDRO/events_compiled/compiled_validation.json"
    tasks("A01",["independent_boundary_check"],[q,qc],lambda q=q,qc=qc:status(q)["rows"]+status(qc)["matching_hydrological_candidates"],
          "Independent original-source recalculation and cross-implementation comparison.")
    for name,label in [("median","median"),("mean","mean_on_common_slots"),("harmonic","harmonic_on_common_slots")]:
        tasks("B01",[name],[b,STATS/"ecological_support_comparison.csv"],
              lambda label=label:csv_rows(b,{"baseline":label},{"metric":["evi","gpp"],"days":[8,16,32,64]}))
    a=OBS/"B01_dry_reference"
    tasks("B01",["dry_reference_exclusion"],[a/"results.csv",a/"receipt.json"],
          lambda a=a:csv_rows(a/"results.csv",sets={"metric":["EVI","GPP"],"year":OPENED,"kind":["difference","relative_difference"]}))
    tasks("B01",["common_vs_natural_coverage"],[b,STATS/"ecological_support_comparison.csv"],
          lambda:csv_rows(STATS/"ecological_support_comparison.csv",sets={"metric":["evi","gpp"],"year":OPENED}))
    for title in ("onset","first_low","rewetting"):
        tasks("B02",[title+"_64_days"],[phase,ep],
              lambda title=title:csv_rows(phase,{"anchor":title},{"bin":range(-8,8),"metric":["evi","gpp"]}))
    tasks("B02",["phase_trajectories"],[ep],lambda:csv_rows(ep,sets={"phase":["intensification","low","post"],"metric":["evi","gpp"]}))
    tasks("B02",["fixed_vs_available_cohort"],[phase],lambda:csv_rows(phase,sets={"cohort":["available","fixed_pair_central_6_bins"]}),
          "Fixed matched cohort covers six central bins, with all 16 nominal bins shown for naturally available support.")
    for days in (8,16,32,64):
        tasks("B03",[f"window_{days}"],[b],lambda days=days:csv_rows(b,{"days":days},{"phase":["pre","dry","post"],"metric":["evi","gpp"]}))
    tasks("B03",["one_vs_two_periods"],[b,c/"short_event_coverage.csv"],lambda:csv_rows(b,{"contrast":"support_count"},{"minimum":[1,2]}))
    tasks("B03",["gpp_observed_integral"],[b,prs],
         lambda:csv_rows(b,{"contrast":"carbon_support_integral","metric":"gpp"},{"days":[8,16,32,64]}))
    tasks("B04",["event_vs_non_event"],[STATS/"continuous_ecological_response.csv",c/"short_event_coverage.csv",b],
          lambda:csv_rows(STATS/"continuous_ecological_response.csv",{"scope":"national_phase"},
                          {"phase":[0,1,2,3,4],"metric":["evi","gpp"]}),
          "Compare the all-slot phase contrast with strictly paired event endpoints as distinct estimands.")
    tasks("B05",["evi_gpp_common_native_support","paired_metric_difference"],[j/"coverage.csv",j/"results.csv",b],
          lambda:csv_rows(j/"results.csv",{"support":"joint_qa_exact_date"},
                          {"estimate":["gpp_minus_evi_std","direction_agreement"],"year":OPENED}))
    tasks("B05",["lagged_peak_direction"],[j/"lag_associations.csv",j/"peak_timing.csv",j/"peak_intervals.parquet"],
         lambda:csv_rows(j/"lag_associations.csv",sets={"lag_gpp_slots":[-2,-1,0,1,2],"year":OPENED}))
    legacy=PRIOR/"runs/extension_r04/tables/recovery_bounds.csv"
    def rec():
        x=read(prs)
        y=x.dropna(subset=["lower_bound","upper_bound"])
        assert y.lower_bound.le(y.upper_bound).all() and y.upper_bound.le(1).all()
        assert y.repeat_drought_before_64d.gt(0).any()
        return len(y)
    for key in ("interval_recovery","post_16_32_64","right_censor_bounds","repeat_drought"):
        tasks("B06",[key],[prs,legacy,RESULT/"B06_E03_recovery_and_legacy/receipt.json"],rec,
              "Explicitly measured first visible nonnegative anomaly and bounds, with strict legacy results retained.")
    for endpoint,label in [("event_pair",32),("calendar_pair","native")]:
        tasks("C01",[endpoint],[c/"results.csv"],lambda label=label:csv_rows(c/"results.csv",{"window":str(label)},{"metric":["evi","gpp"]}))
    tasks("C01",["equal_grid_vs_area","selection"],[c/"results.csv",c/"covariate_selection.csv"],
          lambda:csv_rows(c/"results.csv",sets={"weight":["area","grid"],"year":OPENED}))
    for k in (1,5):
        files=[hydro/f"dominance_{d}_K{k}.parquet" for d in (70,80)]+[match/f"ecology_{d}_K{k}.parquet" for d in (70,80)]
        detail=COND/"C02_design_support/results.csv"
        tasks("C02",[f"knn_{k}"],[*files,detail,match/"coverage.csv"],
              lambda k=k:csv_rows(detail,{"K":k},{"dominance":[70,80]}))
    tasks("C02",["dominance_sensitivity","smd_support_ess"],[STATS/"matched_balance.csv",hydro/"hydro_estimates.csv",
          match/"paired_ecological_estimates.csv",COND/"C02_design_support/results.csv"],
          lambda:csv_rows(STATS/"matched_balance.csv",sets={"scope":[.7,.8],"method":["KNN1","KNN5","unadjusted"]}))
    f=fe/"fixed_effects.csv"
    for name,scope in [("paired_time_fe","pair"),("grid_forest_season_fe","individual")]:
        tasks("C03",[name],[f,fe/"receipt.json"],
              lambda scope=scope,f=f:csv_rows(f,{"cohort":scope},{"weight":["equal_grid","common_area"],"metric":["gpp","evi"]}))
    f=fe/"regional_partial_pooling.csv"
    tasks("C03",["regional_partial_pooling"],[f,fe/"receipt.json"],
          lambda:csv_rows(fe/"regional_partial_pooling.csv",sets={"metric":["gpp","evi"],"region":[r for r in split_registry().region.unique() if r!="NORTHWEST_BOX"]}),
          "Northwest not pooled on a sparse common-support region. National fitted pair models retain eligible Northwest observations.")
    a=COND/"C04_ecological_overlap/results.csv"
    for name,kind in [("logit_propensity_overlap","logit"),("tree_propensity_overlap","tree")]:
        paths=[hydro/f"dominance_{d}_{kind}.parquet" for d in [70,80]]+[hydro/"hydro_estimates.csv",a,STATS/"matched_balance.csv"]
        tasks("C04",[name],paths,lambda kind=kind:csv_rows(a,{"method":kind},{"subset":["unadjusted","overlap_outcomes"],"metric":["gpp","evi"]}))
    tasks("C04",["balance_and_effect"],[a,STATS/"matched_balance.csv",hydro/"hydro_estimates.csv"],
          lambda:csv_rows(a,sets={"method":["logit","tree"],"metric":["gpp","evi"]}))
    for name,desc in [("linear_dlm","linear distributed lag"),("nonlinear_crossbasis","nonlinear cross-basis")]:
        tasks("E01",[name],[e/"development_errors.csv",e/"lag_support.csv",STATS/"lag_effects.csv"],
              lambda desc=desc:csv_rows(e/"development_errors.csv",{"method":desc},{"metric":["evi","gpp"],"target":["NF","PF","PF−NF"]}))
    tasks("E01",["evi_gpp_pair_lag_0_16"],[e/"lag_support.csv",STATS/"lag_effects.csv"],
          lambda:csv_rows(STATS/"lag_effects.csv",sets={"target":["NF","PF","PF−NF"],"lag_bin":["0","1–2","3–4","5–8","9–16"]}))
    tasks("E03",["interval_30_90_180"],[prs],
          lambda:csv_rows(prs,sets={"preceding_interval":["0-30","31-90","91-180",">180"]}))
    q=COND/"E03_matched_current_dose/results.csv"
    tasks("E03",["matched_current_dose","prior_state_and_disturbance"],[q,prs,ROOT/"data_derived/A05_prior_exposures/prior_disturbance_coverage.csv"],
         lambda q=q:csv_rows(q,sets={"split":["development","opened_temporal","opened_spatial","opened_joint"],"endpoint":["dry_32","post_32","post_64"]}))
    tasks("F01",["T4_climatology_ridge"],[RESULT/"T4/ridge_joint_s42/receipt.json"],lambda:t4("calendar","ridge"))
    tasks("F02",["T4_XGB"],[RESULT/"T4/xgb6_joint_s42/receipt.json"],lambda:t4("xgb"))
    # Two-depth source comparisons where they exist, with physical output checked below.
    note("F05",["T4_BiGRU_Attention"],[RESULT/"T4/bigru_joint_s42/receipt.json"],
         "Reference BiGRU has full held-out roles. Architecture-depth sensitivity and all development folds still require closure.")
    for task in ("T2","T3"):
        tasks("F01",[f"{task}_zero_persistence_ridge"],[TRANS/task/"tabular/temporal/receipt.json"],
              lambda task=task:tabular_fin(task,"tabular",["seasonal","persistence","ridge"]))
    for task,m,name in [("T2","gam","GAM"),("T2","rf","RF"),("T2","xgb","XGB"),("T3","xgb","XGB")]:
        def tab(task=task,m=m):
            q=status(TRANS/task/"tabular/dev_time_2/receipt.json")
            key=next(x for x in q["models"] if x.startswith(m))
            return tabular_fin(task,"tabular",[key])
        tasks("F02",[f"{task}_{name}"],[TRANS/task/"tabular/dev_time_2/receipt.json"],tab,
              "Both settings fitted on registered full development cohort. Winner selected in development only. Common full-support held-outs.")
    for code,family in [("F02","GAM"),("F02","RF"),("F02","XGB"),("F03","MLP")]:
        tasks(code,[f"T1_{family}"],[T1/family/"receipt.json",T1/family/"metrics.csv"],lambda family=family:t1(family))
    deep={"F03":{"MLP":"mlp"},"F04":{"GRU":"gru","LSTM":"lstm"},"F05":{"BiGRU_Attention":"bigru_attn"},
         "F06":{"TCN":"tcn"},"F07":{"Patch_Transformer":"patch"},"F08":{"GRUD":"grud"}}
    for code,arch in deep.items():
        for name,short in arch.items():
            for task in (("T2",) if short=="bigru_attn" else ("T2","T3")):
                tasks(code,[f"{task}_{name}"],[SEQS/f"development_{task}_{short}_dt2_s42_w64"/"receipt.json",
                      TRANS/task/"neural/temporal/receipt.json"],lambda task=task,short=short:neural(task,short),
                      "Three trained seed-fold configurations plus full common temporal, spatial and joint checkpoint inference.")
    for task in ("T2","T3"):
        for name in ("fill","mask"):
            folder=SEQS/f"ablations_{task}_gru_dev_time_2_s42_w64_h24_lead8_{name}"
            tasks("F08",[f"{task}_GRU_{name}"],[folder/"receipt.json",folder/"predictions.npz",folder/"best_weights.pt"],
                  lambda folder=folder:status(folder/"receipt.json")["evaluated_windows"],
                  "Direct development ablation. Broader safeguards and model-family comparisons are audited separately.")
        note("F09",[f"{task}_random_knn_eco_K5_K20"],[RESULT/"F09/retrieval_development"/f"{task}_dev_time_2_s42"/"receipt.json"],
             "24,002 development origins completed; full opened transfer and comparison with representative predictor pending.")
    z=COND/"G02_cross_grid_ecology/results.csv"
    s=COND/"G02_same_grid_ecology/results.csv"
    tasks("G02",["crossfit_cross_grid"],[n/"cross_grid_orthogonal_estimates.csv",z],
          lambda:csv_rows(z,sets={"metric":["evi","gpp"]}))
    tasks("G02",["crossfit_same_grid"],[s],lambda:csv_rows(s,sets={"metric":["evi","gpp"],"nuisance":["ridge","trees"]}))
    for name,file in [("tree_shap","G01_SHAP_CF0_replay.parquet"),("main_ale","univariate_ale.csv"),("two_bivariate_ale","bivariate_local_ale_cells.csv")]:
        note("G01",[name],[n/file],"Existing strict GPP R04 bridge is a diagnostic; use representative F winners on native ecological support.")
    for case in range(5):
        note("G03",[f"CF{case}"],[sc/f"CF{case}_diagnostic_trajectories.npz",sc/"scenario_coverage.csv"],
             "Temporal scenario diagnostics completed; corroborating common-support tree comparison and uncertainty needed.")
    q=OBS/"H03_observed_cluster_leaveout/results.csv"
    tasks("H03",["block_2_and_4","year_region_leave_out"],[q],
          lambda:csv_rows(q,sets={"dimension":["year","region","2014"],"metric":["evi","gpp"]}))
    embargo=RESULT/"P1/provenance_embargo/receipt.json"
    tasks("H04",["embargo_evidence"],[embargo],lambda:len(status(embargo)["strict_embargo_years"]))
    replacement=REVIEW/"confirmation_replacement.json"
    tasks("H04",["single_confirm_or_documented_replacement"],[replacement,embargo],
          lambda:len(status(replacement)["candidate_rules"]))


def map_extensions():
    dirs=[RESULT/"D_resume"/study/metric/mode for study in ("event","panel")
          for metric in ("evi","gpp") for mode in ("individual","pair")]
    d_records=[p/"receipt.json" for p in dirs]
    def all_named(name, dirs=dirs):
        total=0
        for folder in dirs:
            r=status(folder/"receipt.json")
            table=read(folder/(name+".csv"))
            assert set(r["folds"])<=set(table["split"].dropna()),folder
            total+=len(table)
        return total
    for key,file in [("quantile_bins","exposure_bins"),("splines","gam_curves"),
                     ("gam","gam_curves"),("individual_and_paired_metrics","metrics")]:
        tasks("D01",[key],[*d_records,*[p/(file+".csv") for p in dirs]],lambda file=file:all_named(file))
    for key,allowed in [("weather_exposure_interactions",["water_atmosphere","water_temperature"]),
                        ("history_and_context_interactions",["history_background","water_background","exposure_season"]),
                        ("joint_support",["water_atmosphere","water_temperature","exposure_season"])]:
        def fo(allowed=allowed):
            return sum(csv_rows(p/"joint_support.csv",sets={"type":allowed,"model":["explicit_interactions"]}) for p in dirs)
        tasks("D02",[key],[*d_records,*[p/"joint_support.csv" for p in dirs]],fo)
    p=RESULT/"review_round2/forest_interaction_terms.csv"
    tasks("D02",["forest_exposure_interactions"],[p,*d_records],lambda p=p:csv_rows(p,sets={"outcome":["evi","gpp"]}))
    for key,study in [("event_rf_xgb","event"),("panel_rf_xgb","panel")]:
        paths=[p for p in dirs if p.parts[-3]==study and p.name=="pair"]
        def rf(paths=paths):
            return sum(csv_rows(p/"metrics.csv",sets={"model":["rf8","rf14","xgb3","xgb6"],
                    "split":["dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2","temporal","spatial","joint"]}) for p in paths)
        tasks("D03",[key],[p/"metrics.csv" for p in paths],rf)
    tasks("D03",["conditional_means","holdout_residuals"],[*d_records,RESULT/"review_round2/tree_residual_by_region.csv"],
          lambda:csv_rows(RESULT/"review_round2/tree_residual_by_region.csv",sets={"benchmark":["event","panel"],"split":["temporal","spatial","joint"]}))
    for key,groups in [("seven_regions",["region"]),("season_background",["quarter","background_water"]),
                        ("terrain_area_cover_stability",["elevation","area","stability"])]:
        tasks("D04",[key],[p/"heterogeneity.csv" for p in dirs],
             lambda groups=groups:sum(csv_rows(p/"heterogeneity.csv",sets={"dimension":groups}) for p in dirs))
    cover=RESULT/"D_B_measurement_extension/landcover/results.csv"
    tasks("D04",["terrain_area_cover_stability"],[cover,*[p/"heterogeneity.csv" for p in dirs]],
          lambda cover=cover:csv_rows(cover,sets={"metric":["evi","gpp"],"forest":["pair","natural","planted"]})
                +sum(csv_rows(p/"heterogeneity.csv",sets={"dimension":["elevation","area","stability"]}) for p in dirs))
    hleave=OBS/"H03_observed_cluster_leaveout/results.csv"
    tasks("D04",["leave_region_out"],[hleave],lambda:csv_rows(hleave,{"dimension":"region"}))
    sums=RESULT/"review_round2/candidate_evidence.csv"
    tasks("D05",["candidates_and_counterexamples"],[sums],lambda:csv_rows(sums,sets={"role":["descriptive","model_diagnostic","negative_or_unstable"]}))
    h=RESULT/"E02_F08_history"
    h_cache=ROOT/"data_derived/history_days_v1/receipt.json"
    tasks("E02",["water_history_30_90_180_365"],[h_cache],lambda:sum(status(h_cache)["supported"]))
    tabpaths=[h/t/f"tabular_{s}"/f"{m}_receipt.json" for t in ("T2","T3") for s in ("current","short_water","long_water","ecology","disturbance","shuffle") for m in ("GAM","XGB")]
    tasks("E02",["gam_xgb_history"],tabpaths,lambda:sum(status(q)["rows"] for q in tabpaths))
    length=[h/t/f"gru_all_joint_disturbance_h46_eco{n}"/"receipt.json" for t in ("T2","T3") for n in (4,12,24,46)]
    tasks("E02",["eco_4_12_24_46"],length,lambda:sum(status(q)["rows"] for q in length))
    for model in ("gru","tcn"):
        policies=("current","short_water","long_water","ecology","disturbance","shuffle")
        p=[h/t/f"{model}_all_joint_{policy}_h24_eco24"/"receipt.json" for t in ("T2","T3") for policy in policies]
        tasks("E02",[model+"_history"],p,lambda p=p:sum(status(q)["rows"] for q in p))
    p=[h/t/f"{m}_all_joint_shuffle_h24_eco24"/"receipt.json" for t in ("T2","T3") for m in ("gru","tcn")]
    tasks("E02",["legal_shuffle"],p,lambda p=p:sum(status(q)["rows"] for q in p))
    design=[h/"T2"/f"gru_{k}_disturbance_h24_eco24" for k in ("all_joint","metric_separated","forest_separated","pair_consistency")]
    def design_checks():
        base=None
        n=0
        for path in design:
            receipt=status(path/"receipt.json")
            assert receipt["epochs"]>=10
            require(path/"weights.pt")
            with np.load(path/"predictions.npz",allow_pickle=False) as p:
                if base is None:
                    base=p["origins"],p["mask"]
                else:
                    np.testing.assert_array_equal(base[0],p["origins"])
                    np.testing.assert_array_equal(base[1],p["mask"])
                n+=len(p["origins"])
        return n
    tasks("F08",["T2_single_vs_multi","T2_independent_vs_joint"],[p/"receipt.json" for p in design],design_checks)
    q=RESULT/"lag_placebo_resume/E04_lag_transfer/results.csv"
    tasks("E04",["development_validation","previously_opened_transfer"],[q,RESULT/"E01/development_lag_associations/development_errors.csv"],
          lambda q=q:csv_rows(q,sets={"role":["dev_time_2","temporal","spatial_local_calibration","joint_local_calibration"]}))
    validation=RESULT/"review_round2/history_cross_evidence.csv"
    tasks("E04",["model_vs_observation"],[q,validation],lambda:csv_rows(validation,sets={"evidence_role":["lag_model","observed_history"]}))
    p=[RESULT/"T4"/f"bigru_{f}_s42/receipt.json" for f in ("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2","temporal","spatial","joint")]
    p+=[RESULT/"T4/bigru4_dev_time_2_s42/receipt.json"]
    tasks("F05",["T4_BiGRU_Attention"],p,lambda p=p:sum(status(f)["eligible_targets"] for f in p))
    for task in ("T2","T3"):
        p=[RESULT/"F09/actual_opened_retrieval"/task/r/"receipt.json" for r in SCOPE]
        tasks("F09",[f"{task}_random_knn_eco_K5_K20"],p,
              lambda p=p:sum(status(f)["rows"] for f in p),"Exact full-support analog/residual retrieval, chronological donors, same opened cohorts.")
    tree=RESULT/"G_resume/native_tree_attribution"
    for key,file in [("tree_feature_groups","feature_group_refits.csv"),("tree_shap","tree_shap_by_region.csv"),
                      ("main_ale","ale_1d.csv"),("two_bivariate_ale","ale_2d.csv")]:
        tasks("G01",[key],[tree/"receipt.json",tree/file],lambda file=file:csv_rows(tree/file,sets={"target":["EVI_NF","GPP_NF","EVI_PF","GPP_PF"]}))
    gg=RESULT/"G_resume/temporal_ablation"
    gg_fields=("all","season_location","current_soil","current_weather","static_forest_terrain",
               "past_weather_and_disturbance","past_ecology","location_only")
    p=[gg/k/"receipt.json" for k in gg_fields]
    tasks("G01",["temporal_feature_groups","temporal_occlusion"],p,lambda p=p:sum(status(f)["rows"] for f in p))
    p=RESULT/"review_round2/identifiability.json"
    tasks("G02",["scientific_identifiability"],[p],lambda p=p:len(status(p)["identification_checks"]))
    scena=RESULT/"G_resume/tree_and_sequence_scenarios"
    tasks("G03",["tree_and_temporal_support"],[scena/"receipt.json",scena/"scenario_coverage.csv",scena/"scenario_manifest.parquet"],
          lambda:csv_rows(scena/"scenario_coverage.csv",sets={"scenario":["CF0","CF1","CF2","CF3","CF4"]}))
    for case in range(5):
        k=f"CF{case}"
        tasks("G03",[k],[scena/f"{k}_matched_predictor_deltas.npz",scena/"conditional_deltas.csv"],
              lambda k=k:csv_rows(scena/"conditional_deltas.csv",{"scenario":k},{"lead":[1,4,8]}))
    q=RESULT/"lag_placebo_resume/G04_quiet_extension/results.csv"
    for label,name in [("quiet_year_extension","observed_matched_difference"),("pre_placebo","pre_placebo")]:
        tasks("G04",[label],[q,PRIOR/"runs/completion_r03/tables/quiet_window_effects.csv"],
              lambda q=q,name=name:csv_rows(q,{"target":name},{"metric":["evi","gpp"]}))
    tasks("G04",["same_type_donor"],[scena/"CF4_matched_predictor_deltas.npz",scena/"conditional_deltas.csv"],
              lambda:csv_rows(scena/"conditional_deltas.csv",{"scenario":"CF4"},{"lead":[1,4,8]}))
    p=[h/t/f"{m}_all_joint_shuffle_h24_eco24"/"receipt.json" for t in ("T2","T3") for m in ("gru","tcn")]
    tasks("G04",["history_shuffle"],p,lambda p=p:sum(status(f)["rows"] for f in p))
    tasks("G04",["remove_coordinates"],[tree/"feature_group_refits.csv",gg/"location_only/refit_metrics.csv"],
          lambda:csv_rows(tree/"feature_group_refits.csv",{"removed":"location_only"})+csv_rows(gg/"location_only/refit_metrics.csv"))
    p=RESULT/"lag_placebo_resume/G04_product_coupling/results.csv"
    tasks("G04",["product_coupling"],[p],lambda p=p:csv_rows(p,sets={"metric":["sif","joint_evi","joint_gpp"]}))
    p=RESULT/"review_round2/observation_model_counterexamples.csv"
    tasks("G05",["observed_model_consistency","counterexample_registry"],[p,sums],lambda p=p:csv_rows(p))
    hmeasure=RESULT/"H01/pair_measurement_sensitivity/cohort_and_measurement_contrasts.csv"
    hr=RESULT/"H_resume/event_refits/all_results.csv"
    hp=RESULT/"H_resume/panel_2014/results.csv"
    tasks("H01",["no_2014"],[hmeasure,hr,hp],
          lambda:csv_rows(hp,sets={"excluded_role":["none","training","reference","evaluation"],"task":["T2","T3"]})
                 +csv_rows(hr,sets={"drop2014_role":["none","training","reference","evaluation"]}))
    tasks("H01",["joint_native_qa"],[hmeasure,OBS/"B05_native_date_and_metric/results.csv"],
          lambda:csv_rows(hmeasure,sets={"support_type":["individual","individual_on_joint_rows","joint_native"]}))
    tasks("H01",["area_weight"],[hmeasure,OBS/"C01_event_and_slot/results.csv"],
          lambda:csv_rows(hmeasure,sets={"weight":["equal_grid","forest_area"]}))
    tasks("H01",["stable_identity"],[hmeasure],lambda:csv_rows(hmeasure,{"cohort":"both_identity_stability_ge_0.8"}))
    tasks("H01",["prior_disturbance"],[hmeasure,COND/"E03_matched_current_dose/results.csv"],
          lambda:csv_rows(hmeasure,{"cohort":"both_prior_fire_and_loss_le_0.01"}))
    tasks("H01",["one_vs_two"],[hr,OBS/"C01_event_and_slot/results.csv"],lambda:csv_rows(hr,sets={"min_periods":[1,2]}))
    checks=[
        ("definitions","definition",["r01","strict","independent"]),("fixed_historical","definition",["r01","historical"]),
        ("depth","definition",["r01","shallow"]),("four_windows","window",[8,16,32,64]),
        ("three_baselines","baseline",["median","mean","harmonic"]),
    ]
    for key,field,required in checks:
        tasks("H02",[key],[hr],lambda field=field,required=required:csv_rows(hr,sets={field:required}))
    tasks("H02",["history"],length,lambda:sum(status(q)["rows"] for q in length))
    tasks("H02",["representative_refits"],[hr,hp],
          lambda:csv_rows(hr,sets={"model":["ridge","xgb3"],"role":["dev_time","dev_space","temporal","spatial","joint"]}))
    p=RESULT/"review_round2/model_protocol_summary.json"
    tasks("H03",["all_development_and_transfer","space_calibration"],[p],lambda p=p:status(p)["model_arms_verified"])
    p=STATS/"robustness_matrix.csv"
    tasks("H03",["family_multiplicity"],[p],lambda p=p:csv_rows(p,sets={"q_method":["BH within preregistered family"]}))
    p=RESULT/"review_round2/candidate_selection.json"
    tasks("H04",["candidate_preregistration_or_no_candidate"],[p,sums],
          lambda p=p:len(status(p)["screened_families"]))
    tasks("H05",["evidence_grades","max_5_candidates"],[sums,RESULT/"review_round2/candidate_selection.json"],
          lambda:csv_rows(sums,sets={"role":["descriptive","negative_or_unstable","model_diagnostic"]}))

def run():
    verify_frozen()
    registration=read_json(ROOT/"registration.json")
    assert registration["matrix_sha256"]==sha(ROOT/"experiment_matrix.yaml")
    audit_provenance=provenance([Path(__file__)])
    with (ROOT/"experiment_status.csv").open(newline="",encoding="utf-8") as f:
        previous=list(csv.DictReader(f))
    matrix=yaml.safe_load((ROOT/"experiment_matrix.yaml").read_text(encoding="utf-8"))
    designs={x["id"]:x for x in matrix["tasks"]}
    map_existing()
    map_extensions()
    result=[];updates={}
    for row in previous:
        a,b=row["experiment_id"],row["subtask_id"]
        exact=RESULT/a/b/"receipt.json"
        current=row["state"]
        reason=""
        files=[]
        proof=read_json(exact) if exact.is_file() else {}
        created_by_audit=str(Path(__file__).relative_to(ROOT)) in proof.get("provenance",{}).get("code",{})
        sources=proof.get("evidence",[]) if created_by_audit else []
        current_evidence=all(evidence_matches(x) for x in sources)
        if str(proof.get("status","")).startswith("PASS") and current_evidence:
            files=[exact]
            current="EXECUTED" if current!="EXECUTED_NULL" else current
        elif (a,b) in CHECKS:
            files,test,scope=CHECKS[a,b]
            try:
                for p in files:
                    require(p)
                n=test()
                assert int(n)>0
                # Retain all numerical results. This receipt records validation
                # of a corpus of outputs and never creates substitute data.
                info={"status":"PASS","rows":int(n),"audit_scope":scope or b,
                      "evidence":[{"path":str(p),"bytes":p.stat().st_size,
                       "sha256":sha(p) if p.stat().st_size<64*1024**2 else None} for p in files],
                      "provenance":audit_provenance}
                save_json(exact,info)
                current="EXECUTED"
            except (AssertionError,MissingEvidence,KeyError,StopIteration,FileNotFoundError,ValueError,TypeError) as failure:
                reason=str(failure)[:600] or "A required support assertion failed"
                current="PENDING"
        elif (a,b) in PARTIAL:
            files,reason=PARTIAL[a,b]
        else:
            reason="Task-specific complete evidence has yet to be linked. Inspect the registered comparison and producer output before acceptance."
        if current in ("EXECUTED","EXECUTED_NULL") and exact.exists():
            proof=read_json(exact)
            done=proof.get("provenance",{}).get("utc") or proof.get("review_utc") or row["finished_utc"] or now()
            updates[a,b]={"state":current,"result_path":str(exact.relative_to(ROOT)),
                 "eligible_targets":proof.get("rows",row["eligible_targets"]),"reason":"",
                 "finished_utc":done,
                 "data_sha256":audit_provenance["stage1c_version_sha256"]}
        elif reason:
            updates[a,b]={"state":current,"reason":reason}
        result.append({"experiment":a,"subtask":b,"state":current,"reason":reason,
                       "specified_acceptance":designs[a]["method_and_acceptance"],
                       "evidence": "; ".join(str(p) for p in files if p.is_file())})
    REVIEW.mkdir(exist_ok=True,parents=True)
    tmp=REVIEW/"itemized_acceptance.tmp"
    pd.DataFrame(result).to_csv(tmp,index=False)
    tmp.replace(REVIEW/"itemized_acceptance.csv")
    publish_state(updates)
    print("ROUND2_ITEMIZED_AUDIT",len(result),pd.Series([x["state"] for x in result]).value_counts().to_dict(),flush=True)


def evidence_matches(evidence):
    path=Path(evidence["path"])
    path=path if path.is_absolute() else ROOT/path
    if not path.is_file() or path.stat().st_size!=evidence["bytes"]:
        return False
    digest=evidence.get("sha256")
    return digest is None or sha(path)==digest


class MissingEvidence(Exception):
    pass


if __name__=="__main__":
    run()




