"""Calendar, physics, QA, area weighting and strict data contracts."""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import ndtri
from .config import Blocked, ROOT

KNOWN = ["pre_mm_sum", "t_c_mean", "vpd_kpa_mean", "sm_mean", "sm_min", "sm_pct_mean", "sm_pct_min", "sm_decline_max", "season_sin", "season_cos", "slot_days"]
STATIC = ["forest_code", "elevation_m", "slope_deg"]

def calendar(start_year, end_year, step, prefix):
    rows = []
    for year in range(start_year, end_year + 1):
        jan, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
        count = 73 if step == 5 else 23
        for i in range(count):
            start = jan + pd.Timedelta(days=i * step)
            stop = end if i == count - 1 else start + pd.Timedelta(days=step)
            rows.append({f"{prefix}_id": f"{year}-{i+1:02d}", "year": year, f"{prefix}_of_year": i + 1, "start": start, "end_exclusive": stop, "n_days": (stop-start).days})
    return pd.DataFrame(rows)

def root_moisture(sm1, sm2, sm3):
    a = np.stack([sm1, sm2, sm3], axis=-1).astype(float)
    valid = np.isfinite(a).all(axis=-1) & ((a >= 0) & (a <= 1)).all(axis=-1)
    return np.where(valid, a @ np.array([.07, .21, .72]), np.nan)

def vpd(t, td):
    def es(x):
        return .6108 * np.exp(17.27 * np.asarray(x) / (np.asarray(x) + 237.3))
    return np.maximum(0, es(t) - es(td))

def modis_qa(raw, summary, detailed, allow_marginal=False):
    raw, s, d = np.asarray(raw), np.asarray(summary), np.asarray(detailed)
    valid = np.isfinite(raw) & (raw >= -2000) & (raw <= 10000) & np.isfinite(s) & np.isfinite(d)
    bits = np.nan_to_num(d, nan=65535).astype(np.uint16)
    valid &= (s <= (1 if allow_marginal else 0)) & (s >= 0)
    valid &= (bits & ((1 << 10) | (1 << 14) | (1 << 15))) == 0
    return np.where(valid, raw * .0001, np.nan), valid

def weighted_pixels(values, overlap_m2, valid, total_type_area_m2, min_fraction=.6):
    values, area, valid = np.asarray(values), np.asarray(overlap_m2), np.asarray(valid, bool)
    if total_type_area_m2 <= 0 or (area < 0).any():
        raise ValueError("Invalid area")
    mask = valid & np.isfinite(values) & np.isfinite(area) & (area > 0)
    effective = area[mask].sum()
    fraction = effective / total_type_area_m2
    if fraction > 1 + 1e-6:
        raise ValueError("Overlapping area exceeds original forest area")
    mean = np.average(values[mask], weights=area[mask]) if effective and fraction >= min_fraction else np.nan
    return {"value": mean, "qa_fraction": fraction, "valid_pixels": int(mask.sum()), "valid_area_m2": effective}

def percentile(value, reference, minimum=15):
    r = np.asarray(reference)
    r = r[np.isfinite(r)]
    if not np.isfinite(value) or len(r) < minimum:
        return np.nan
    return 100 * ((r < value).sum() + .5 * (r == value).sum()) / len(r)

def make_pentads(daily, minimum=15):
    data = daily.copy()
    data["year"] = data.date.dt.year
    data["pentad_of_year"] = np.minimum((data.date.dt.dayofyear - 1) // 5 + 1, 73)
    cal = calendar(int(data.year.min()), int(data.year.max()), 5, "pentad")
    agg = data.groupby(["grid_id", "year", "pentad_of_year"], sort=True).agg(sm=("sm_0_100", "mean"), valid_days=("sm_0_100", "count")).reset_index().merge(cal, on=["year", "pentad_of_year"])
    agg["valid"] = agg.valid_days == agg.n_days
    agg.loc[~agg.valid, "sm"] = np.nan
    agg["sm_percentile"] = np.nan
    for _, group in agg.groupby(["grid_id", "pentad_of_year"]):
        ref = group.loc[group.year.between(1981, 2000), "sm"].values
        agg.loc[group.index, "sm_percentile"] = [percentile(x, ref, minimum) for x in group.sm]
    return agg.sort_values(["grid_id", "start"]).reset_index(drop=True)

def hydro_slots(daily, pentads):
    """Use day-of-year reference percentiles; no pentad straddles a slot boundary."""
    data = daily.copy()
    data["doy"] = data.date.dt.dayofyear
    data["year"] = data.date.dt.year
    data["sm_pct"] = np.nan
    for _, g in data.groupby(["grid_id", "doy"]):
        ref = g.loc[g.year.between(1981, 2000), "sm_0_100"].values
        vals = g.sm_0_100.to_numpy()
        ref = ref[np.isfinite(ref)]
        if len(ref) >= 15:
            p = 100 * ((ref[:, None] < vals).sum(axis=0) + .5 * (ref[:, None] == vals).sum(axis=0)) / len(ref)
            p[~np.isfinite(vals)] = np.nan
            data.loc[g.index, "sm_pct"] = p
    data["slot_of_year"] = np.minimum((data.date.dt.dayofyear - 1) // 16 + 1, 23)
    data["decline"] = data.groupby(["grid_id", "year", "slot_of_year"]).sm_pct.diff().mul(-1).clip(lower=0)
    agg = data.loc[data.year >= 2001].groupby(["grid_id", "year", "slot_of_year"]).agg(pre_mm_sum=("pre_mm", lambda x: x.sum(min_count=len(x))), t_c_mean=("t_c", "mean"), vpd_kpa_mean=("vpd_kpa", "mean"), sm_mean=("sm_0_100", "mean"), sm_min=("sm_0_100", "min"), sm_pct_mean=("sm_pct", "mean"), sm_pct_min=("sm_pct", "min"), sm_decline_max=("decline", "max"), hydro_valid_days=("sm_0_100", "count")).reset_index()
    cal = calendar(2001, 2020, 16, "slot").rename(columns={"start": "slot_start", "end_exclusive": "slot_end_exclusive", "n_days": "days_in_slot"})
    agg = agg.merge(cal, on=["year", "slot_of_year"])
    agg["season_sin"] = np.sin(2*np.pi*(agg.slot_of_year - 1)/23)
    agg["season_cos"] = np.cos(2*np.pi*(agg.slot_of_year - 1)/23)
    agg["slot_days"] = agg.days_in_slot
    # Incomplete slots retain missingness instead of averaging a partial exposure silently.
    agg.loc[agg.hydro_valid_days < agg.days_in_slot, KNOWN[:8]] = np.nan
    return agg

def validate_table(df, key, data_mode):
    if not set(key).issubset(df.columns) or df.duplicated(key).any():
        raise ValueError(f"Missing/duplicate primary key: {key}")
    if "data_mode" not in df or set(df.data_mode.dropna()) != {data_mode}:
        raise ValueError("Real/synthetic provenance isolation violation")
    if "forest_type" in df and not set(df.forest_type.dropna()) <= {"PF", "NF"}:
        raise ValueError("Unknown forest origin code; do not guess CVP encoding")
    if "evi" in df and not df.evi.dropna().between(-.2, 1).all():
        raise ValueError("EVI units/range invalid or fill values unmasked")
    if "slot_start" in df:
        if not (df.slot_end_exclusive > df.slot_start).all():
            raise ValueError("Invalid half-open slot")
        for _, g in df.groupby("sample_id"):
            if not g.slot_start.is_monotonic_increasing:
                raise ValueError("Series not chronological")
    return True

def synthetic(cfg):
    """Known seasonal process, correlated weather, drought pulses, PF/NF null effect."""
    rng = np.random.default_rng(cfg["run"]["seed"])
    cal = calendar(1981, 2020, 5, "pentad")
    daily_parts, samples = [], []
    n = cfg["data"]["synthetic_grids"]
    dates = pd.date_range("1981-01-01", "2020-12-31")
    # Mapping calendar resets annually including leap-year final pentad.
    pindex = np.repeat(np.arange(len(cal)), cal.n_days.values)
    for g in range(n):
        grid = f"virtual_{g:03d}"
        phase = 2*np.pi*(cal.pentad_of_year.to_numpy()-1)/73
        mean = .29 + .035*np.sin(phase) + .002*(g % 3)
        sm = mean + .03*rng.normal(size=len(cal))
        for year in range(2004, 2021, 2):
            # Two predetermined disturbance families; never tuned to output metrics.
            fast = (g + year//2) % 2 == 0
            pulse = [55,39,18,10,12,15,22,35,55] if fast else [55,39,36,33,30,26,23,19,17,15,16,22,38,55]
            onset = 24 + (g % 2)*2
            for j,p in enumerate(pulse):
                k = int(cal.index[(cal.year==year) & (cal.pentad_of_year==onset+j)][0])
                ref = sm[(cal.year<=2000) & (cal.pentad_of_year==onset+j)]
                sm[k] = np.quantile(ref, p/100)
        smd = sm[pindex]
        t = 16 + 10*np.sin(2*np.pi*(dates.dayofyear.to_numpy()-80)/365.25) + .2*(g%3)
        dryness = np.maximum(0, .3-smd)
        t = t + 5*dryness
        dew = t - 3 - 30*dryness
        pre = np.maximum(0, 3 + 30*(smd-.3) + rng.normal(0,.5,len(dates)))
        part = pd.DataFrame({"grid_id":grid,"date":dates,"sm1":smd+.01,"sm2":smd+.005,"sm3":smd-(.07*.01+.21*.005)/.72,"pre_mm":pre,"t_c":t,"dewpoint_c":dew,"vpd_kpa":vpd(t,dew),"ssrd_mj":12+3*np.sin(2*np.pi*dates.dayofyear/365.25),"qa":True,"data_mode":"synthetic","vpd_method":"daily_mean_approximation"})
        part["sm_0_100"] = root_moisture(part.sm1,part.sm2,part.sm3)
        if g == n-1:
            mask = part.date.between("2018-07-01","2018-07-08")
            part.loc[mask,["sm1","sm2","sm3","sm_0_100"]] = np.nan
            part.loc[mask,"qa"] = False
        daily_parts.append(part)
        for kind in ["PF","NF"]:
            samples.append({"sample_id":grid+"_"+kind,"grid_id":grid,"forest_type":kind,"forest_code":int(kind=="PF"),"map_year":2000,"mask_version":"virtual-null-type-v1","lon":np.nan,"lat":np.nan,"x_km":(g//2)*250,"y_km":(g%2)*30,"area_km2":40,"forest_fraction":.4,"elevation_m":200+15*(g%2),"slope_deg":8+(g%2),"climate_stratum":"virtual_temperate","block_id":f"vblock_{g//2}","crs":"VIRTUAL_KM_NOT_GEOGRAPHIC","data_mode":"synthetic"})
    daily = pd.concat(daily_parts,ignore_index=True)
    pent = make_pentads(daily)
    slots = hydro_slots(daily,pent)
    series = []
    for sample in samples:
        s = slots.loc[slots.grid_id==sample["grid_id"]].sort_values("slot_start").copy()
        base = .43 + .10*s.season_sin.to_numpy()
        stress = np.maximum(0, (30 - s.sm_pct_min.fillna(50).to_numpy())/100)
        lag = np.zeros(len(s))
        for i in range(1,len(s)):
            lag[i] = .6*lag[i-1] + .8*stress[i-1]
        evi = base*(1-lag) + rng.normal(0,.012,len(s))
        valid = rng.random(len(s)) >= .025
        s["sample_id"],s["evi"],s["ndvi"] = sample["sample_id"],np.where(valid,evi,np.nan),np.where(valid,evi*1.2+.05,np.nan)
        s["evi_valid"],s["ndvi_valid"],s["qa_fraction"] = valid,valid,np.where(valid,.9,.3)
        s["obs_doy_summary"] = s.slot_start.dt.dayofyear+7
        s["data_mode"] = "synthetic"
        series.append(s)
    return pd.DataFrame(samples),daily,pent,pd.concat(series,ignore_index=True)

def read_real_inputs(cfg):
    folder = ROOT / "data/processed/real"
    paths = [folder/f"{x}.parquet" for x in ("samples","hydro_daily","eco_series")]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise Blocked("Missing verified real inputs: " + ", ".join(missing))
    samples,daily,series = [pd.read_parquet(p) for p in paths]
    for df,key in [(samples,["sample_id"]),(daily,["grid_id","date"]),(series,["sample_id","slot_id"])]:
        validate_table(df,key,"real")
    if "source_id" not in samples or "source_id" not in daily or "source_id" not in series:
        raise ValueError("Real source_id provenance required")
    if samples.crs.isna().any() or samples.map_year.isna().any():
        raise ValueError("Unknown map year/CRS")
    if samples.forest_fraction.lt(cfg["data"]["min_forest_fraction"]).any():
        raise ValueError("Forest fraction threshold failed")
    if (series.evi_valid & series.qa_fraction.lt(cfg["data"]["min_qa_area_fraction"])).any():
        raise ValueError("QA coverage inconsistent with evi_valid")
    if not set(KNOWN).issubset(series):
        raise ValueError("Missing slot climate columns: " + str(set(KNOWN)-set(series)))
    # PF/NF of one grid must share exactly the same meteorological exposure.
    shared = series.groupby(["grid_id","slot_id"])[KNOWN].nunique(dropna=False)
    if (shared > 1).any().any():
        raise ValueError("PF/NF grid exposure differs")
    return samples,daily,make_pentads(daily),series
