"""Synthesize genuinely available results and verify cross-model protocol coverage."""
import argparse
import csv
from collections import Counter
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import ROOT, now, provenance, read_json, save_json, sha, verify_frozen
from src.observation_resume import summarize

REVIEW=ROOT/"runs/review_round2"
RES=ROOT/"runs"
TS=ROOT/"tables"


def read(path):
    if path.exists():
        return pd.read_csv(path, low_memory=False)
    return pd.DataFrame()


def safe_csv(x,path):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    x.to_csv(tmp,index=False)
    tmp.replace(path)


def proof_hierarchy():
    verify_frozen()
    p=REVIEW/"identifiability.json"
    record={
        "status":"PASS_POLICY_GUARD",
        "exposure":"Within-grid changes in pre-specified root-zone deficiency, or observed forest-dominant grids with overlap.",
        "target":"Observed EVI/GPP conditional associations and defined temporal forecasts.",
        "identification_checks":[
            {"assumption":"exchangeability","status":"not verified","fact":"Frozen public layers do not observe stand age, management, and local soil traits sufficiently."},
            {"assumption":"spatial independence and interference","status":"not verified","fact":"Both forest classes share grid hydrology, and climate events span grid blocks."},
            {"assumption":"positivity","status":"restricted","fact":"Only actual measured support and overlap weights enter effects; unsupported donors and forest combinations are rejected."},
            {"assumption":"time ordering","status":"audited","fact":"Historical forest map must precede target issue. Histories ending after an issue and sealed targets are excluded."},
            {"assumption":"intervention alignment","status":"unidentified","fact":"Environmental donor changes are not interventions assigning a forest type, and model outputs are not observed counterfactual responses."},
        ],
        "provenance":provenance([Path(__file__)])
    }
    save_json(p,record)


def d_summaries():
    forest=[];res=[]
    for folder in sorted((RES/"D_resume").glob("*/*/*")):
        if not (folder/"receipt.json").exists():
            continue
        study,metric,cohort=folder.parts[-3:]
        mod=folder/"explicit_interactions.joblib"
        if cohort=="individual" and mod.exists():
            pipeline=joblib.load(mod)["model"]
            scaler,model=pipeline.steps
            q=joblib.load(mod)["columns"]
            cols=list(scaler[1].feature_names_in_)
            a=pd.read_csv(folder/"exposure_bins.csv")
            for index,c in enumerate(cols):
                if not c.startswith("is_planted__"):
                    continue
                field=c.split("__")[1]
                s=a[(a.feature==field)&(a.split=="dev_time_2")].pivot_table(index="bin",columns="forest",values="grids",aggfunc="min")
                common=s.dropna().min(axis=1) if set(s)>= {"natural","planted"} else pd.Series(dtype=float)
                forest.append({"benchmark":study,"outcome":metric,"term":c,"weight":model[1].coef_[index]/scaler[1].scale_[index],
                              "held_fold":"dev_time_2","shared_bins_ge100_grids":int(common.ge(100).sum()),
                              "min_shared_ge100":int(common[common.ge(100)].min()) if common.ge(100).any() else 0})
        if cohort!="pair":
            continue
        cols0=["grid_id","year","block_2","block_4","region","response"]
        metrics=pd.read_csv(folder/"metrics.csv")
        for fold in ("temporal","spatial","joint"):
            src=folder/f"{fold}_predictions.parquet"
            t=pd.read_parquet(src)
            for name in (k for k in t.columns if k.startswith(("rf","xgb"))):
                x=t[cols0].copy()
                x["absolute_error"]=(t[name]-t.response).abs()
                x["residual"]=t[name]-t.response
                for region,z in [("all",x),*x.groupby("region",observed=True)]:
                    res.append({"benchmark":study,"metric":metric,"split":fold,"model":name,"region":region,
                                "mae":z.absolute_error.mean(),**summarize(z,"residual")})
    for name,r in [("forest_interaction_terms.csv",forest),("tree_residual_by_region.csv",res)]:
        if r:
            safe_csv(pd.DataFrame(r),REVIEW/name)


def merge_tables():
    model=[]
    for path in (RES/"F_transfer/common_v1").glob("*/*/*/metrics.csv"):
        m=read(path);model.append(m.assign(source_path=str(path.relative_to(ROOT))))
    for path in (RES/"F_event_extended/fits").glob("*/metrics.csv"):
        m=read(path).rename(columns={"fold":"role","MAE":"mae","R2":"r2","RMSE":"rmse"})
        model.append(m.assign(source_path=str(path.relative_to(ROOT))))
    for path in (RES/"T4").glob("*/metrics.csv"):
        bits=path.parent.name.split("_")
        m=read(path).rename(columns={"mae_pp":"mae","rmse_pp":"rmse","bias_pp":"bias"})
        model.append(m.assign(task="T4",model=bits[0],role="_".join(bits[1:-1]),unit="MPDD percentage points",
                               source_path=str(path.relative_to(ROOT))))
    for path in (RES/"F09/actual_opened_retrieval").glob("*/*/metrics.csv"):
        model.append(read(path).assign(source_path=str(path.relative_to(ROOT))))
    if model:
        safe_csv(pd.concat(model,ignore_index=True),TS/"model_metrics.csv")

    ablation=[]
    for path in (RES/"G_resume/temporal_ablation").glob("*/*_metrics.csv"):
        ablation.append(read(path).assign(variant=path.parent.name,approach=path.stem,task="T2",source_path=str(path.relative_to(ROOT))))
    for path in (RES/"E02_F08_history").glob("*/*/*metrics.csv"):
        ablation.append(read(path).assign(variant=path.parent.name,approach=path.stem,task=path.parts[-3],source_path=str(path.relative_to(ROOT))))
    joint=RES/"review_round2/history_joint_support.csv"
    if joint.exists():
        ablation.append(read(joint))
    tree=RES/"G_resume/native_tree_attribution/feature_group_refits.csv"
    if tree.exists():
        ablation.append(read(tree).assign(task="T2",approach="native_tree_refit",source_path=str(tree.relative_to(ROOT))))
    if ablation:
        safe_csv(pd.concat(ablation,ignore_index=True),TS/"model_ablation.csv")

    learning=[]
    for path in (RES/"F02_learning_curves").glob("*/*/results.csv"):
        learning.append(read(path).assign(source_path=str(path.relative_to(ROOT))))
    if learning:
        safe_csv(pd.concat(learning,ignore_index=True),TS/"model_learning_curves.csv")
    resources=[]
    for path in sorted((RES/"sequence").glob("*/config.json")):
        try:
            q=read_json(path)
            r=read_json(path.with_name("receipt.json"))
        except FileNotFoundError:
            continue
        if not r.get("elapsed_seconds"):
            continue
        resources.append({"run":path.parent.name,"task":q["task"],"model":q["model"],"fold":q["fold"],
                          "seed":q["seed"],"device":q["device_actual"],"parameters":q["actual_parameters"],
                          "epochs":r.get("epochs"),"eligible_training":q["full_training_window_count"],
                          "seen_independent_windows":r["trained_unique_windows"],"eval_windows":r["evaluated_windows"],
                          "processed_windows":r["processed_windows"],"fit_seconds":r["elapsed_seconds"],
                          "windows_per_second":r["processed_windows"]/r["elapsed_seconds"],
                          "peak_cuda_bytes":r["peak_gpu_allocated_bytes"],
                          "curve":str(path.with_name("train_curve.csv").relative_to(ROOT))})
    if resources:
        safe_csv(pd.DataFrame(resources),TS/"model_training_resources.csv")

    cov=RES/"G_resume/tree_and_sequence_scenarios/scenario_coverage.csv"
    manifest=RES/"G_resume/tree_and_sequence_scenarios/scenario_manifest.parquet"
    if cov.exists() and manifest.exists():
        m=read(cov).assign(full_manifest=str(manifest.relative_to(ROOT)))
        safe_csv(m,TS/"scenario_manifest.csv")


def history_common_targets():
    from src.common_transfer import concat_pair
    from src.sequence_data import PACK
    from src.stratified_score import paired_interval_by_grid

    out=[]
    grid=pd.read_parquet(PACK/"grid_registry.parquet")
    fold=RES/"E02_F08_history"
    checked={}
    cohort_name=("evi_nf","gpp_nf","evi_pf","gpp_pf","evi_pair","gpp_pair")
    for f in sorted(fold.glob("*/*/receipt.json")):
        datafile=f.with_name("predictions.npz")
        with np.load(datafile,allow_pickle=False) as record:
            orig,obs,fit=record["origins"],record["observations"],record["prediction"]
            truth=obs[:,[0,3,7]]
            pred=fit[:,[0,3,7]]
            key=f.parts[-3]
            if key in checked:
                np.testing.assert_array_equal(orig,checked[key][0])
                np.testing.assert_array_equal(truth,checked[key][1])
            else:
                checked[key]=(orig,truth)
            y,p=concat_pair(truth),concat_pair(pred)
            common=np.isfinite(truth).all(axis=2)
            for hi,lead in enumerate((1,4,8)):
                j=orig[common[:,hi],1]
                n=np.bincount(j,minlength=len(grid))
                for k,target in enumerate(cohort_name):
                    diff=p[common[:,hi],hi,k]-y[common[:,hi],hi,k]
                    existing=np.abs(y[common[:,hi],hi,k])
                    ae=np.bincount(j,weights=np.abs(diff),minlength=len(grid))
                    base=np.bincount(j,weights=existing,minlength=len(grid))
                    g,nb,e,l,u=paired_interval_by_grid(ae,n,base,grid,2)
                    out.append({"task":key,"variant":f.parent.name,"approach":"all_four_native_targets",
                                "target":target,"lead":lead,"rows":len(j),"grids":g,"blocks_2":nb,
                                "mae":np.mean((ae/n.clip(min=1))[n>0]),
                                "delta_vs_seasonal":e,"l95_2":l,"u95_2":u,
                                "source_path":str(datafile.relative_to(ROOT))})
    if out:
        safe_csv(pd.DataFrame(out),REVIEW/"history_joint_support.csv")


def bh(x):
    a=x.to_numpy(dtype=float)
    ok=np.isfinite(a)
    result=np.full(len(a),np.nan)
    p=a[ok]
    if len(p):
        order=np.argsort(p)
        q=p[order]*len(order)/np.arange(1,len(order)+1)
        result[np.flatnonzero(ok)[order]]=np.minimum.accumulate(q[::-1])[::-1].clip(0,1)
    return result


def robustness():
    branches=[
        ("same_grid_event_measurement",RES/"observation_resume/H03_observed_cluster_leaveout/results.csv"),
        ("pre_event_recovery",COND_PATH/"E03_matched_current_dose/results.csv"),
        ("ecological_metric_agreement",RES/"observation_resume/B05_native_date_and_metric/results.csv"),
        ("paired_event_robustness_refit",RES/"H_resume/event_refits/all_results.csv"),
        ("phase_placebo",RES/"lag_placebo_resume/G04_quiet_extension/results.csv"),
        ("water_lag_model_transport",RES/"lag_placebo_resume/E04_lag_transfer/results.csv"),
        ("scenario_diagnostic",RES/"G_resume/tree_and_sequence_scenarios/conditional_deltas.csv"),
    ]
    rows=[]
    for family,path in branches:
        q=read(path)
        if q.empty:
            continue
        q=q.assign(multiplicity_family=family,source_path=str(path.relative_to(ROOT)),
                   q_method="BH within preregistered family")
        for scale in (2,4):
            if f"p_{scale}" in q:
                q[f"q_{scale}"]=bh(q[f"p_{scale}"])
        rows.append(q)
    if rows:
        safe_csv(pd.concat(rows,ignore_index=True),TS/"robustness_matrix.csv")


COND_PATH=RES/"condition_resume"


def findings():
    e=read(RES/"lag_placebo_resume/E04_lag_transfer/results.csv")
    rep=read(COND_PATH/"E03_matched_current_dose/results.csv")
    if len(e) and len(rep):
        x=e.assign(evidence_role="lag_model",source="E04_lag_transfer")
        y=rep.assign(evidence_role="observed_history",source="E03_matched_current_dose")
        safe_csv(pd.concat([x,y],ignore_index=True),REVIEW/"history_cross_evidence.csv")
    f=[]
    s=read(RES/"cross_grid_hydro/hydro_estimates.csv")
    if len(s):
        q=s[(s.scope.eq(.8))&(s.method.isin(["KNN1","KNN5","tree_overlap","logit_overlap"]))]
        for k,r in enumerate(q.itertuples()):
            f.append({"finding":f"R2-C-{k:02}","role":"negative_or_unstable" if r.lower<=0<=r.upper else "descriptive",
               "contrast":r.outcome+" "+r.method+" 80% dominant forest", "effect":r.difference_pp,
               "lower":r.lower,"upper":r.upper,"n":r.n,"units":"MPDD percentage points",
               "alternative_explanation":"Spatial climate and stand attributes can vary with forest composition",
               "source_path":"runs/cross_grid_hydro/hydro_estimates.csv"})
    s=read(RES/"B05/sif_grid_support_and_comparison/adjacent_year_anomaly_agreement.csv")
    if len(s):
        q=s[(s.region.eq("All"))&(s.cohort.isin(["joint_evi","joint_gpp"]))]
        for k,r in enumerate(q.itertuples()):
            f.append({"finding":f"R2-S-{k:02}","role":"descriptive",
              "contrast":f"{r.previous} → {r.latest} {r.cohort} with mixed SIF", "effect":r.pearson,
              "lower":r.pearson_lo,"upper":r.pearson_hi,"n":r.n,"units":"Pearson r",
              "alternative_explanation":"Product coupling and shared support; no forest-specific SIF",
              "source_path":"runs/B05/sif_grid_support_and_comparison/adjacent_year_anomaly_agreement.csv"})
    q=read(RES/"G_resume/tree_and_sequence_scenarios/conditional_deltas.csv")
    if len(q):
        p=q[(q.lead.eq(1))&(q.target_component.isin([2,3]))]
        for k,r in enumerate(p.itertuples()):
            f.append({"finding":f"R2-G-{k:02}","role":"model_diagnostic","contrast":r.scenario+" "+r.model,
               "effect":r.effect,"lower":getattr(r,"lo_2",np.nan),"upper":getattr(r,"hi_2",np.nan),"n":r.n,
               "units":"EVI anomaly" if r.target_component==2 else "kg C m-2 day-1",
               "alternative_explanation":"Conditional substitution of plausible inputs, not an ecological intervention",
               "source_path":"runs/G_resume/tree_and_sequence_scenarios/conditional_deltas.csv"})
    h=read(RES/"observation_resume/H03_observed_cluster_leaveout/results.csv")
    if len(h):
        for role,s in h[h.dimension.eq("2014")].groupby(["metric","min_periods"]):
            for k,r in enumerate(s.itertuples()):
                f.append({"finding":f"R2-H-{role[0]}-{role[1]}-{k}","role":"negative_or_unstable" if getattr(r,"lo_2",np.nan)<=0<=getattr(r,"hi_2",np.nan) else "descriptive",
                 "contrast":f"R01 pre/dry 32-day paired {r.metric}, {r.removed}, minimum {r.min_periods} periods",
                 "effect":r.effect,"lower":getattr(r,"lo_2",np.nan),"upper":getattr(r,"hi_2",np.nan),"n":r.n,
                 "units":"EVI anomaly" if r.metric=="evi" else "kg C m-2 day-1",
                 "alternative_explanation":"Target selection under native QA and event duration",
                 "source_path":"runs/observation_resume/H03_observed_cluster_leaveout/results.csv"})
    if not f:
        return
    output=pd.DataFrame(f)
    safe_csv(output,REVIEW/"candidate_evidence.csv")
    safe_csv(output,TS/"finding_registry_round2.csv")
    s=output[output.role.ne("descriptive")].copy()
    s["consistency_check"]="Compare support, units and matched response before considering concordance. Observed outcomes are separate from model shifts."
    safe_csv(s,REVIEW/"observation_model_counterexamples.csv")


def protocol_model_gate():
    ro=("dev_time_2","temporal","spatial_local_calibration","spatial_no_calibration","joint_local_calibration","joint_no_calibration")
    rs=RES/"F_transfer/common_v1"
    arch=("mlp","gru","lstm","tcn","patch","grud","bigru_attn")
    ready=[];missing=[];verified_weights={}
    def check(path, require_keys=(), expected="PASS"):
        if not path.is_file():
            missing.append(str(path.relative_to(ROOT)))
            return None
        value=read_json(path)
        assert value["status"]==expected and all(k in value for k in require_keys), path
        return value

    for task in ("T2","T3"):
        stratified=check(RES/"F_stratified"/task/"receipt.json",("years_and_roles","sealed_years_read"))
        if stratified:
            assert stratified["years_and_roles"]==32 and not stratified["sealed_years_read"]
        for role in ro:
            names=[rs/task/m/role/"receipt.json" for m in ("neural","tabular")]
            values=[check(p,("models","common_support_sha256","count_origins")) for p in names]
            if all(values):
                assert values[0]["common_support_sha256"]==values[1]["common_support_sha256"]
                assert values[0]["count_origins"]==values[1]["count_origins"]
                assert values[0]["local_ecological_history"]==values[1]["local_ecological_history"]
                assert not any(q["frozen_years_opened"] for q in values)
                for item in values:
                    for row in item["models"].values():
                        path=row["artifact"]
                        if path not in verified_weights:
                            verified_weights[path]=sha(ROOT/path)
                        assert verified_weights[path]==row["sha256"], path
                ready.append((task,role,values[0]["count_origins"]))
            retrieval_dir=RES/"F09/actual_opened_retrieval"/task/role
            analog=check(retrieval_dir/"receipt.json",("rows","donors","history_calibration"))
            if analog and all(values):
                assert analog["rows"]==values[0]["count_origins"]
                assert analog["history_calibration"]==values[0]["local_ecological_history"]
                assert (retrieval_dir/"donor_origins.npy").stat().st_size>0
                with np.load(retrieval_dir/"donor_coverage.npz",allow_pickle=False) as frame:
                    assert frame["coverage"].shape[1:]==(3,2,3,4)
                    assert (frame["coverage"]>=0).all() and frame["coverage"].max()>0
                    year=int(frame["years"][-1])
                with np.load(retrieval_dir/f"year_{year}.npz",allow_pickle=False) as a, np.load(
                    rs/task/"neural"/role/f"year_{year}.npz",allow_pickle=False) as b:
                    np.testing.assert_array_equal(a["origins"],b["origins"])
                    np.testing.assert_array_equal(a["truth"],b["truth"])
                    calendar=np.load(ROOT/"data_derived/sequence_arrays_v1/calendar.npy",allow_pickle=False)
                    library=np.load(retrieval_dir/"donor_origins.npy",allow_pickle=False)
                    origins=a["origins"]
                    assert len(library)==analog["donors"] and not set(calendar[library[:,0],3])&{2015,2016}
                    sample=np.linspace(0,len(origins)-1,32,dtype=int)
                    donor=a["donor_weather"][sample]
                    issue=calendar[origins[sample,0],0]
                    ends=calendar[library[donor,0]+7,1:3].max(axis=2)
                    assert (ends<=issue[:,None]).all()
                ready.append((task,role+" retrieval",analog["rows"]))
        for n in arch:
            if task=="T3" and n=="bigru_attn":
                continue
            for fold in (1,2):
                p=RES/"sequence"/f"spatial_remaining_{task}_{n}_dev_space_{fold}_s42_w64_h24_lead8_age"/"receipt.json"
                value=check(p,("evaluated_windows","epochs"),"DEVELOPMENT_TRAINED")
                if value:
                    assert value["epochs"]>=10 and value["evaluated_windows"]>=10000
        for role in ("dev_time_1","dev_space_0","dev_space_1","dev_space_2"):
            p=RES/"review_round2/tabular_development"/f"{task}_{role}.json"
            check(p)
    for family in ("ridge","GAM","RF","XGB","MLP"):
        p=RES/"F_event_extended/fits"/family/"receipt.json"
        value=check(p,("folds","transfer_arms","sealed_years_read"))
        if value:
            assert set(value["folds"])=={"dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2"}
            assert set(value["transfer_arms"])=={"temporal","spatial","joint"}
            assert not value["sealed_years_read"]
            ready.append(("T1",family,value["rows"]))
    for task in ("T1","T2","T3"):
        for family in (("XGB",) if task=="T3" else ("GAM","RF","XGB")):
            p=RES/"F02_learning_curves"/task/family/"receipt.json"
            value=check(p,("rows","development_fold"))
            if value:
                assert value["development_fold"]=="dev_time_2" and value["rows"]>0
    for family in ("calendar","ridge","xgb6","bigru"):
        for role in ("dev_time_1","dev_time_2","dev_space_0","dev_space_1","dev_space_2","temporal","spatial","joint"):
            p=RES/"T4"/f"{family}_{role}_s42"/"receipt.json"
            value=check(p,("eligible_targets","fit_positive_tail_pp","embargoed_ecology_read"))
            if value:
                assert not value["embargoed_ecology_read"] and value["eligible_targets"]>0
                ready.append(("T4",family+" "+role,value["eligible_targets"]))
    save_json(REVIEW/"common_model_roles_pending.json",{"complete_arms":ready,"missing":missing,"provenance":provenance([Path(__file__)])})
    if not missing:
        save_json(REVIEW/"model_protocol_summary.json",{"status":"PASS","model_arms_verified":len(ready),"arms":ready,
                     "space_two_calibration_roles":True,"frozen_parameters_verified":verified_weights,
                     "provenance":provenance([Path(__file__)])})


def candidate_gate():
    if not (REVIEW/"candidate_evidence.csv").exists():
        return
    inputs=[RES/"H_resume/event_refits/receipt.json",RES/"lag_placebo_resume/E04_lag_transfer/receipt.json",
            RES/"G_resume/tree_and_sequence_scenarios/receipt.json",REVIEW/"model_protocol_summary.json"]
    if not all(p.exists() for p in inputs):
        return
    # The follow-up order depends on independent measurement, mechanism
    # discrimination and stability across named supporting comparisons.
    families=[
        ("paired_native_eco","同网格森林生态差值",RES/"observation_resume/C01_event_and_slot/results.csv",
         {"window":"32","min_periods":2,"weight":"grid"},"effect","grids",3,3,
         "EVI/GPP quality and window selection may change the matched population.",
         "Freeze the same grid, event and paired dates in a new independent vegetation product; compare one versus two native periods."),
        ("water_definition","水文定义与森林景观组成",RES/"cross_grid_hydro/hydro_estimates.csv",
         {"scope":.8},"difference_pp","n",3,2,
         "Dominant forest landscapes differ in precipitation, soil and management.",
         "Freeze root-zone definition and compare independent overlap-weighted landscapes and matched natural/planted field sites."),
        ("history_recovery","同剂量重复干旱和恢复",COND_PATH/"E03_matched_current_dose/results.csv",
         {"endpoint":"post_32"},"effect","grids",3,2,
         "Drought timing and measurable exposure duration may vary with drought history.",
         "Register comparable drought trajectories and age groups on new years, with independently measured disturbance and recovery."),
        ("product_agreement","EVI/GPP 与混合 SIF",RES/"B05/sif_grid_support_and_comparison/adjacent_year_anomaly_agreement.csv",
         {"region":"All"},"pearson","n",2,3,
         "A mixed SIF cell cannot independently resolve planted–natural differences.",
         "Match actual native dates and common areas using satellite SIF and independent flux observations, before screening for direction."),
        ("conditional_substitution","真实供体条件替换",RES/"G_resume/tree_and_sequence_scenarios/conditional_deltas.csv",
         {"lead":1},"effect","n",1,2,
         "Standardized donor substitution can change multiple correlated conditions.",
         "Hold outputs and complete donor rules fixed and test paired scenarios against future observed matched trajectories."),
    ]
    ranked=[]
    for key,name,path,filters,effect,support,information,verifiability,alternative,validation in families:
        q=read(path)
        for column,value in filters.items():
            q=q[q[column].eq(value)]
        available=q[q[effect].notna() & q[support].ge(100)]
        assert len(available)>0, key
        # Agreement is computed within an outcome and exposure contrast. Raw
        # directions across different outcomes or substitutions are incomparable.
        design=[k for k in ("metric","outcome","type","dose","target_component","scenario","cohort") if k in available]
        groups=available.groupby(design,observed=True,dropna=False) if design else [("all",available)]
        agreements=[max(s[effect].gt(0).mean(),s[effect].lt(0).mean()) for _,s in groups if len(s)>=2]
        stability=float(np.mean(agreements)) if agreements else None
        ranking_score=information+verifiability+(stability or 0)
        ranked.append({"phenomenon":key,"name":name,"adequate_support_rows":len(available),
            "min_support":int(available[support].min()),"maximum_support":int(available[support].max()),
            "within_contrast_direction_agreement":stability,"scientific_information":information,
            "independent_check_feasibility":verifiability,"ranking_score":ranking_score,
            "grade":5 if key=="conditional_substitution" else 2,
            "competing_explanation":alternative,"discriminating_next_study":validation,
            "source_path":str(path.relative_to(ROOT))})
    ranked.sort(key=lambda q:(-q["ranking_score"],q["phenomenon"]))
    safe_csv(pd.DataFrame(ranked),TS/"exploratory_followup_order.csv")
    observed=read(REVIEW/"candidate_evidence.csv")
    grade=observed.role.map({"descriptive":1,"negative_or_unstable":4,"model_diagnostic":5})
    observed=observed.assign(evidence_grade=grade)
    safe_csv(observed,TS/"finding_registry_round2.csv")
    safe_csv(pd.DataFrame([
        {"grade":1,"meaning":"reproduced description","evidence":"Round 1 water event crosswalk and direct frozen observations"},
        {"grade":2,"meaning":"exploratory candidate","evidence":"See exploratory follow-up order and measurement constraints"},
        {"grade":3,"meaning":"new independent evidence","evidence":"No clean independent target was available"},
        {"grade":4,"meaning":"negative or unstable","evidence":"Cluster-interval and 2014 sensitivity rows remain in finding ledger"},
        {"grade":5,"meaning":"model diagnostic","evidence":"Exact family and conditional donor design in scenario ledger"},
        {"grade":6,"meaning":"not identifiable or insufficient support","evidence":"Stand age, within-grid water, counterfactual forest assignment; see identifiability.json"},
    ]),TS/"evidence_grades.csv")
    save_json(REVIEW/"candidate_selection.json",{"status":"PASS_POLICY_GUARD","screened_families":[q["phenomenon"] for q in ranked],
           "clean_confirmatory_targets":False,"twenty_fifteen_twenty_sixteen_opened":False,
           "confirmatory_candidates_locked":[],"reason":"Original holdout access is not proven clean and an independent external target version has not been supplied. No inference on sealed targets is permitted.",
           "exploratory_followup_index":[q["phenomenon"] for q in ranked],
           "rule":"Order five distinct follow-ups by ecological information, independent measurement feasibility and descriptive directional agreement within comparable support. Do not rank on p values or model R2.",
           "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    REVIEW.mkdir(exist_ok=True,parents=True)
    proof_hierarchy()
    d_summaries()
    history_common_targets()
    merge_tables()
    robustness()
    findings()
    protocol_model_gate()
    candidate_gate()
    print("ROUND2_EVIDENCE_SYNTHESIS_READY",flush=True)
