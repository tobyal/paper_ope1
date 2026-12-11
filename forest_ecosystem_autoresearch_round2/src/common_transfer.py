"""Replay frozen T2/T3 checkpoints on the full shared opened benchmark."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
from pathlib import Path
import time

import joblib
import numpy as np
import pandas as pd
from scipy.interpolate import BSpline
import torch

from .common import EMBARGO, ROOT, provenance, read_json, save_json, sha
from .sequence_baselines import features, prior_anomaly
from .sequence_data import legal_target_windows
from .sequence_models import ARCHITECTURES, Data, Forecast, find_windows

RESULT = ROOT / "runs/F_transfer/common_v1"
LEADS = (1, 4, 8)
TARGETS = ("EVI_NF", "GPP_NF", "EVI_PF", "GPP_PF", "EVI_PF_minus_NF", "GPP_PF_minus_NF")
ROLES = {
    "dev_time_2": (2013, 2014, False, True),
    "temporal": (2017, 2020, False, True),
    "spatial_local_calibration": (2006, 2014, True, True),
    "spatial_no_calibration": (2006, 2014, True, False),
    "joint_local_calibration": (2017, 2020, True, True),
    "joint_no_calibration": (2017, 2020, True, False),
}
NEURAL = {
    "T2": ARCHITECTURES,
    "T3": tuple(m for m in ARCHITECTURES if m != "bigru_attn"),
}
TABULAR = {
    "T2": ("seasonal", "persistence", "ridge", "gam4", "gam6", "rf8", "rf14", "xgb3", "xgb6"),
    "T3": ("seasonal", "persistence", "ridge", "xgb3", "xgb6"),
}


def models(task, family, data, device):
    paths = {}
    result = {}
    first = torch.device("cpu")
    a, b, c, *_ = data.batch(data.dev[:1], first, "age")
    options = NEURAL[task] if family == "neural" else TABULAR[task]
    if family == "tabular":
        def rank(name):
            table = pd.read_csv(ROOT/"runs/sequence_baselines"/f"{task}_{name}_dev_time_2_s42"/"metrics.csv")
            return -table.query('scope == "national" and weight == "equal_grid"').skill_vs_seasonal.mean()
        options = ["seasonal","persistence","ridge"]
        for group in (("gam4","gam6"),("rf8","rf14"),("xgb3","xgb6")):
            choices = [m for m in group if m in TABULAR[task]]
            if choices:
                options.append(min(choices,key=rank))
    for model in options:
        if family == "neural":
            p = ROOT / "runs/sequence" / f"development_{task}_{model}_dt2_s42_w64"
            config = read_json(p / "config.json")
            assert (config["fold"], config["seed"], config["history"], config["horizon"]) == ("dev_time_2", 42, 24, 8)
            assert read_json(p / "receipt.json")["epochs"] >= 10
            src = p / "best_weights.pt"
            net = Forecast(model, config["width"], a.shape[-1], b.shape[-1], c.shape[-1], 24, 8, "age")
            net.load_state_dict(torch.load(src, weights_only=True, map_location="cpu"))
            result[model] = net.to(device).eval()
        else:
            p = ROOT / "runs/sequence_baselines" / f"{task}_{model}_dev_time_2_s42"
            assert read_json(p / "receipt.json")["full_split_support"]
            src = p / "parameters.joblib"
            fitted = joblib.load(src)
            np.testing.assert_array_equal(fitted["seasonal_ref"], data.season)
            np.testing.assert_array_equal(fitted["target_scale"], data.target_sd)
            result[model] = fitted["estimators"]
        paths[model] = {"artifact": str(src.relative_to(ROOT)), "sha256": sha(src)}
    return result, paths


def concat_pair(a):
    return np.concatenate((a, a[..., 2:] - a[..., :2]), axis=-1)


class AdditiveSplinePredictor:
    """Evaluate an existing fitted GAM without materializing its spline matrix."""

    def __init__(self, pipeline):
        transformer, ridge = (model for _, model in pipeline.steps)
        assert transformer.extrapolation=="linear" and transformer.degree==3
        assert not transformer.include_bias and not transformer.sparse_output
        coeff = ridge.coef_.reshape(len(transformer.bsplines_),-1)
        self.intercept = float(ridge.intercept_)
        self.terms = []
        for feature,(basis,row) in enumerate(zip(transformer.bsplines_,coeff)):
            if not np.any(row):
                continue
            weights = np.r_[row, 0]
            values = basis.c @ weights
            spline = BSpline(basis.t, values, basis.k, extrapolate=False)
            lo, hi = basis.t[basis.k], basis.t[-basis.k-1]
            lo_slope = basis(lo, nu=1)[:basis.k] @ weights[:basis.k]
            hi_slope = basis(hi, nu=1)[-basis.k:] @ weights[-basis.k:]
            self.terms.append((feature, spline, lo, hi, lo_slope, hi_slope))

    def predict(self, data):
        result = np.full(len(data), self.intercept, np.float64)
        contiguous=np.ascontiguousarray(data.T)
        for feature,spline,lo,hi,lower,upper in self.terms:
            x=contiguous[feature]
            covariate = np.clip(x.astype(np.float64), lo, hi)
            result += spline(covariate) + (x-covariate)*np.where(x<lo, lower, upper)
        return result.astype(np.float32)


def fast_gam(data, fitted):
    supported = data.dev[np.linspace(0,len(data.dev)-1,6000,dtype=int)]
    delta={}
    for mode in ("age","none"):
        x=features(data,supported,history_mode=mode)[0]
        x=x[:,[0,3,7]].reshape(-1,x.shape[-1])
        for name in (n for n in fitted if n.startswith("gam")):
            models=[AdditiveSplinePredictor(q) for q in fitted[name]]
            worst=0
            for ordinary, compiled in zip(fitted[name],models):
                before=ordinary.predict(x)
                after=compiled.predict(x)
                np.testing.assert_allclose(before,after,rtol=3e-5,atol=2e-5)
                worst=max(worst,float(np.max(np.abs(before-after))))
            delta[name,mode]=worst
    optimized={name: [AdditiveSplinePredictor(q) for q in val] if name.startswith("gam") else val
               for name,val in fitted.items()}
    return optimized, {str(k):v for k,v in delta.items()}


def add(stats, fit, truth, w, j, work, lead, name):
    p = fit.astype(np.float64)
    y = truth.astype(np.float64)
    err = p - y
    parts = (w, w*y, w*p, w*y*y, w*p*p, w*y*p, w*err, w*err**2, w*abs(err),
             w*abs(y), (w > 0).astype(float))
    for k, value in enumerate(parts):
        stats[name][lead, work, k] += np.bincount(j, weights=value, minlength=stats[name].shape[-1])


def scores(group, grid, task, role, weighting):
    out = []
    splits = [("all", np.ones(len(grid), dtype=bool))]
    splits += [(str(r), grid.region.eq(r).to_numpy()) for r in sorted(grid.region.unique())]
    for model, counts in group.items():
        for a, lead in enumerate(LEADS):
            for b, target in enumerate(TARGETS):
                for region, mask in splits:
                    value = counts[a, b][:, mask].copy()
                    present = value[0] > 0
                    x = value[:, present]
                    n = int(x[-1].sum())
                    if not n:
                        continue
                    avg_weight = x[0]/x[-1] if weighting == "historical_forest_area" else np.ones(len(x[-1]))
                    x[:-1] /= x[0].copy()
                    _, sy, sp, syy, spp, syp, e, mse, mae, base, _count = np.average(x,axis=1,weights=avg_weight)
                    var = max(0., syy-sy**2)
                    pvar = max(0., spp-sp**2)
                    rec = {
                        "task": task, "role": role, "model": model, "lead": lead, "target": target,
                        "region": region, "weighting": weighting, "target_rows": n, "grids": int(present.sum()),
                        "unit": "EVI" if "EVI" in target else "kg C m-2 day-1", "mae": mae,
                        "rmse": np.sqrt(mse), "bias": e, "r2": 1-mse/var if var > 0 else np.nan,
                        "anomaly_r": (syp-sy*sp)/np.sqrt(var*pvar) if var*pvar > 0 else np.nan,
                        "skill_vs_seasonal": 1-mae/base if base > 0 else np.nan,
                    }
                    for block in (2, 4):
                        labels = grid[f"block_{block}"].to_numpy()[mask][present]
                        c = pd.factorize(labels)[0]
                        groups = np.bincount(c)
                        delta = (x[8] - x[9])
                        score = np.bincount(c, weights=avg_weight*(delta-np.average(delta,weights=avg_weight)))
                        se = np.sqrt(len(groups)/(len(groups)-1)*np.sum(score**2))/avg_weight.sum() if len(groups)>1 else np.nan
                        rec.update({f"blocks_{block}":len(groups), f"delta_l95_{block}":mae-base-1.96*se, f"delta_u95_{block}":mae-base+1.96*se})
                    out.append(rec)
    return pd.DataFrame(out)


def batch_predictions(data, ids, family, fitted, device, local):
    history_mode = "age" if local else "none"
    if family == "neural":
        a,b,c,y,m = data.batch(ids, device, history_mode)
        with torch.inference_mode():
            p = {k: net(a,b,c)[:,[0,3,7]].cpu().numpy()*data.target_sd for k,net in fitted.items()}
        return y[:,[0,3,7]].cpu().numpy()*data.target_sd, m[:,[0,3,7]].cpu().numpy().astype(bool), p
    x,y,m = features(data, ids, history_mode=history_mode)
    x = x[:,[0,3,7]]
    y = y[:,[0,3,7]] * data.target_sd
    m = m[:,[0,3,7]]
    base = np.zeros_like(y)
    latest = prior_anomaly(data, ids)[0] if local else base[:,0]
    flat = x.reshape(-1, x.shape[2])
    result = {}
    for model, estimators in fitted.items():
        if model == "seasonal":
            result[model] = base
        elif model == "persistence":
            result[model] = np.broadcast_to(latest[:,None,:], y.shape)
        else:
            result[model] = np.stack([a.predict(flat).reshape(len(flat)//3,3)*data.target_sd[k] for k,a in enumerate(estimators)], axis=2)
    return y, m, result


def existing_development_year(task, year, ids, data, fitted):
    """Restore exact grid, issue, lead and component keys from the old benchmark."""
    shape = (len(ids), len(LEADS), 4)
    key = pd.MultiIndex.from_arrays([data.cal[ids[:, 0], 0], data.grid.grid_id.to_numpy()[ids[:, 1]]])
    assert key.is_unique
    origins_by_day = set(data.cal[ids[:, 0], 0])
    source = {"origins": ids}
    for model in fitted:
        baseline = ROOT / "runs/sequence_baselines" / f"{task}_{model}_dev_time_2_s42"
        paths = sorted((baseline / "predictions").glob("*.parquet"))
        assert paths
        result = np.full(shape, np.nan, dtype=np.float32)
        observed = np.full(shape, np.nan, dtype=np.float32)
        for path in paths:
            rows = pd.read_parquet(path, columns=[
                "grid_id", "origin_day", "lead", "target", "predicted_anomaly", "observed_anomaly"
            ], filters=[("origin_day", ">=", min(origins_by_day)), ("origin_day", "<=", max(origins_by_day))])
            rows = rows[rows.target.isin(TARGETS[:4])]
            if rows.empty:
                continue
            oi = key.get_indexer(pd.MultiIndex.from_frame(rows[["origin_day", "grid_id"]]))
            li = pd.Index(LEADS).get_indexer(rows.lead)
            qi = pd.Index(TARGETS[:4]).get_indexer(rows.target)
            assert min(oi.min(), li.min(), qi.min()) >= 0
            assert not np.isfinite(observed[oi, li, qi]).any()
            result[oi, li, qi] = rows.predicted_anomaly.to_numpy()
            observed[oi, li, qi] = rows.observed_anomaly.to_numpy()
        assert np.array_equal(np.isfinite(result), np.isfinite(observed))
        if "truth" in source:
            np.testing.assert_array_equal(observed, source["truth"])
        else:
            reconstructed = np.concatenate([
                np.where(m[:, [0, 3, 7]], y[:, [0, 3, 7]]*data.target_sd, np.nan)
                for _, y, m in (features(data, ids[i:i+16384]) for i in range(0, len(ids), 16384))
            ]).astype(np.float32)
            np.testing.assert_array_equal(observed, reconstructed)
            source["truth"] = observed
        source[model] = result
    return source


def run_role(task, family, role, data, fitted, paths, device, workers, compatibility):
    out = RESULT / task / family / role
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".role.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("F_COMMON_ALREADY_RUNNING", task, family, role, flush=True)
        else:
            if not (out / "receipt.json").exists():
                evaluate_role(task, family, role, data, fitted, paths, device, workers, out, compatibility)


def evaluate_role(task, family, role, data, fitted, paths, device, workers, out, compatibility):
    clock = time.monotonic()
    start, end, reserved, local = ROLES[role]
    times = legal_target_windows(data.cal, task, 8)
    times = times[np.isin(data.cal[times,3], range(start,end+1))]
    sites = np.flatnonzero(data.grid.space_reserved.to_numpy() == reserved)
    assert not set(data.cal[times,3]) & EMBARGO
    assert (data.grid.iloc[sites].space_reserved == reserved).all()
    if reserved:
        assert not set(data.grid.block_2.iloc[np.unique(data.train[:,1])]) & set(data.grid.block_2.iloc[sites])
    origins = find_windows(data.y, data.cal, sites, times, 8, data.season)
    cohorts = defaultdict(int)
    layout = (len(LEADS), len(TARGETS), 11, len(data.grid))
    groups = {w: {m: np.zeros(layout, np.float64) for m in fitted} for w in ("equal_grid", "historical_forest_area")}
    cert = hashlib.sha256()
    verified_n = 0
    for year in range(start,end+1):
        part = out / f"year_{year}.npz"
        ids_year = origins[data.cal[origins[:,0],3] == year]
        if part.exists():
            with np.load(part,allow_pickle=False) as artifact:
                np.testing.assert_array_equal(artifact["origins"], ids_year)
                source = {k: artifact[k] for k in artifact.files}
        elif family == "tabular" and role == "dev_time_2":
            source = existing_development_year(task, year, ids_year, data, fitted)
        else:
            buffer = defaultdict(list)
            step = 1536 if family == "neural" else 9216
            def predict(i):
                return batch_predictions(data, ids_year[i:i+step], family, fitted, device, local)

            chunks = range(0, len(ids_year), step)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                groups_of_chunks = (chunks[i:i+workers] for i in range(0, len(chunks), workers))
                for batch in groups_of_chunks:
                    for y, mask, p in pool.map(predict, batch):
                        buffer["truth"].append(np.where(mask, y, np.nan))
                        for m, value in p.items():
                            assert np.isfinite(value[mask]).all()
                            buffer[m].append(np.where(mask, value, np.nan).astype(np.float32))
            source = {k:np.concatenate(v) for k,v in buffer.items()}
            source["origins"] = ids_year
        if not part.exists():
            tmp = part.with_name(f".{part.name}.tmp.npz")
            np.savez_compressed(tmp, **source)
            tmp.replace(part)
        cert.update(ids_year.astype("<i4").tobytes())
        y = source["truth"]
        cert.update(np.packbits(np.isfinite(y).ravel()).tobytes())
        for lead in range(3):
            yi = concat_pair(y[:,lead])
            sites_y = ids_year[:,1]
            area = data.area[ids_year[:,0]//46, sites_y]
            area = np.column_stack([area[:,0], area[:,0], area[:,1], area[:,1],area.min(axis=1),area.min(axis=1)])
            for k, label in enumerate(TARGETS):
                v = np.isfinite(yi[:,k])
                cohorts[(LEADS[lead], label)] += int(v.sum())
                if not v.any():
                    continue
                ox = yi[v,k]; j=sites_y[v]
                for m in fitted:
                    px = concat_pair(source[m][:,lead])[v,k]
                    add(groups["equal_grid"], px, ox, np.ones(len(j)), j, k, lead, m)
                    add(groups["historical_forest_area"], px, ox, area[v,k], j, k, lead, m)
        verified_n += len(ids_year)
        print("F_COMMON_YEAR",task,family,role,year,len(ids_year),flush=True)
    table = pd.concat([scores(a,data.grid,task,role,w) for w,a in groups.items()],ignore_index=True)
    table.to_csv(out/"metrics.csv",index=False)
    assert len(origins) == verified_n > 0
    save_json(out/"receipt.json",{
        "status":"PASS","task":task,"family":family,"role":role,"count_origins":verified_n,
        "common_support_sha256":cert.hexdigest(),"models":paths, "shared_labels_across_models":True,
        "trained_using_dev_time_2_only":True, "local_ecological_history":local,
        "frozen_years_opened":False,"targets":{f"{h}_{k}":v for (h,k),v in cohorts.items()},
        "existing_development_predictions_reused":family=="tabular" and role=="dev_time_2",
        "spline_prediction_equivalence_max_scaled_error":compatibility,
        "seconds":time.monotonic()-clock,"provenance":provenance([Path(__file__)]),
    })


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--task",choices=["T2","T3"],required=True)
    p.add_argument("--family",choices=["neural","tabular"],required=True)
    p.add_argument("--device",default="cpu")
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--fast-gam",action="store_true")
    p.add_argument("--roles",nargs="+",default=list(ROLES),choices=list(ROLES))
    args=p.parse_args()
    torch.set_num_threads(2)
    device=torch.device(args.device)
    if device.type=="cuda":
        torch.cuda.set_per_process_memory_fraction(.19,device)
    data=Data(args.task,24,8,"dev_time_2",42)
    fitted,paths=models(args.task,args.family,data,device)
    if args.workers > 1:
        assert args.family == "tabular" and device.type == "cpu"
        for predictors in fitted.values():
            for estimator in predictors:
                if "n_jobs" in estimator.get_params(deep=False):
                    estimator.n_jobs = 1
    compatibility={}
    if args.fast_gam:
        fitted,compatibility=fast_gam(data,fitted)
        print("F_COMMON_GAM_EQUIVALENCE",compatibility,flush=True)
    for role in args.roles:
        run_role(args.task,args.family,role,data,fitted,paths,device,args.workers,compatibility)


if __name__=="__main__":
    main()

