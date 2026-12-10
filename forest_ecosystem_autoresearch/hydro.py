"""Drought event extraction and forest-area exposure summaries."""
import argparse
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from common import BASE, ROOT, PROTOCOL, grids, days, date_strings, require_frozen, parquet_atomic, json_atomic

YEARS = np.arange(1981, 2015)
PENTADS = 73
SOIL = "rootzone_soil_moisture"
FIELDS = [SOIL + "_mean", "precipitation_mm_sum", "vpd_kpa_mean", "temperature_c_mean"]
START = np.concatenate([days(f"{y}-01-01") + np.arange(73) * 5 for y in YEARS])
END = np.r_[START[1:], days("2015-01-01")] - 1


def read_pentads(grid):
    matrix = np.full((len(FIELDS), len(grid), len(YEARS) * 73), np.nan, dtype=np.float64)
    index = pd.Index(grid.grid_id)
    columns = ["grid_id", "pentad", "period_start", "period_end", "period_days",
               "calendar_complete", SOIL + "_valid_days", *FIELDS]

    def load_year(year):
        paths = sorted((BASE / "hydrology_pentad" / f"year={year}").glob("*.parquet"))
        assert len(paths) == 34, (year, len(paths))
        return pd.concat([pq.ParquetFile(p).read(columns=columns, use_threads=False).to_pandas()
                          for p in paths], ignore_index=True)

    # Keep at most two years of in-flight Arrow data during decoding.
    with ThreadPoolExecutor(max_workers=2) as pool:
        current = pool.submit(load_year, int(YEARS[0]))
        for i, year in enumerate(YEARS):
            f = current.result()
            current = pool.submit(load_year, int(YEARS[i+1])) if i+1 < len(YEARS) else None
            rows = index.get_indexer(f.grid_id)
            f = f.loc[rows >= 0]
            rows = rows[rows >= 0]
            slot = f.pentad.to_numpy() - 1
            assert len(f) == len(grid) * 73 and not f.duplicated(["grid_id", "pentad"]).any()
            assert ((slot >= 0) & (slot < 73)).all()
            cols = i * 73 + slot
            assert np.array_equal(days(f.period_start), START[cols])
            assert np.array_equal(days(f.period_end), END[cols])
            assert (f.period_days.to_numpy() == END[cols]-START[cols]+1).all()
            valid = f.calendar_complete & f[SOIL + "_valid_days"].eq(f.period_days)
            assert f.loc[~valid, FIELDS[0]].isna().all()
            if not f[FIELDS[0]].dropna().between(0, 1).all():
                raise ValueError("Frozen soil moisture is outside physical range")
            matrix[:, rows, cols] = f[FIELDS].to_numpy().T
            if i % 5 == 4 or year == YEARS[-1]:
                print("PENTADS_SCANNED_THROUGH", year, flush=True)
    return matrix


def percentile_ranks(matrix, lo, hi):
    """Midrank CDF conditional on grid and numbered pentad."""
    values = matrix.reshape(-1, len(YEARS), 73)
    reference = values[:, (YEARS >= lo) & (YEARS <= hi), :]
    ranks = np.full(values.shape, np.nan, dtype=np.float32)
    need = np.ceil(.85 * reference.shape[1])
    for left in range(0, len(values), 192):
        chunk = values[left:left+192]
        ref = reference[left:left+192, :, :]
        count = np.isfinite(ref).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            for i in range(len(YEARS)):
                target = chunk[:, i:i+1, :]
                below = (ref < target).sum(axis=1)
                equal = (ref == target).sum(axis=1)
                ranks[left:left+192, i, :] = np.where(
                    (count >= need) & np.isfinite(target[:, 0, :]),
                    (below + .5 * equal) * 100 / count, np.nan,
                )
    return ranks.reshape(matrix.shape)


def candidates(p):
    """Yield each dry run once, including unanchored, short and censored candidates."""
    dry = p <= 20
    ends = np.flatnonzero(np.diff(dry, prepend=False, append=False))
    finite = np.isfinite(p)
    anchors = np.flatnonzero((p > 40) | ~finite)
    previous_stop = -1
    for crossing, stop in ends.reshape(-1, 2):
        prior = anchors.searchsorted(crossing) - 1
        onset = (int(anchors[prior]) if prior >= 0 and finite[anchors[prior]]
                 and anchors[prior] >= previous_stop else -1)
        previous_stop = stop
        minimum = int(crossing)
        while minimum + 1 < stop and p[minimum+1] <= p[minimum]:
            minimum += 1
        while minimum > crossing and p[minimum-1] == p[minimum]:
            minimum -= 1
        recovered = stop < len(p) and finite[stop]
        reason = "accepted"
        if onset < 0:
            reason = "no_observed_above40_anchor"
        elif not recovered:
            reason = "right_edge" if stop == len(p) else "missing_pentad"
        elif stop - onset < 4:
            reason = "shorter_than_four_pentads"
        yield onset, crossing, minimum, stop, reason, recovered


def average(a):
    return float(a.mean()) if a.size and np.isfinite(a).all() else np.nan


def extract(grid, matrix, spec):
    lo, hi = PROTOCOL[spec + "_hydro_reference"]
    ranks = percentile_ranks(matrix[0], lo, hi)
    output = []
    for i, g in enumerate(grid.itertuples(index=False)):
        p = ranks[i]
        precipitation = matrix[1, i]
        annual = precipitation[:22*73].reshape(22, 73).sum(axis=1)
        mean_annual_precip = average(annual[np.isfinite(annual)])
        for onset, dry, minimum, stop, status, recovered in candidates(p):
            yr = int(YEARS[(onset if onset >= 0 else dry)//73])
            if yr < PROTOCOL["historical_target"][0]:
                continue
            slope = (40 - float(p[minimum])) / (minimum - onset) if onset >= 0 else np.nan
            event_type = ("FD" if slope >= 5 else "SD") if onset >= 0 else "unknown"
            # Use the first post-recovery 4 pentads up to the next known >40-to-dry onset later.
            post = precipitation[stop:stop+4] if recovered and stop+4 <= len(p) else precipitation[:0]
            output.append((f"{g.grid_id}:{START[dry]}", g.grid_id, g.region, g.block_2, g.block_4,
                           yr, onset, dry, minimum, stop, status, event_type, slope,
                           float(p[minimum]), float(matrix[0,i,minimum]), int(stop-dry),
                           int(END[stop-1]-START[onset]+1) if onset >= 0 else np.nan,
                           int(START[stop]-START[minimum]) if recovered else np.nan,
                           recovered, mean_annual_precip, average(matrix[3,i,dry:min(stop,dry+4)]),
                           average(matrix[2,i,dry:min(stop,dry+4)]),
                           float(post.sum()) if post.size and np.isfinite(post).all() else np.nan))
    columns = ["hydro_event_id", "grid_id", "region", "block_2", "block_4", "year",
               "onset_idx", "dry_idx", "minimum_idx", "stop_idx", "status", "drought_type",
               "speed_pp_per_pentad", "first_minimum_percentile", "first_minimum_soil_m3_m3",
               "dry_pentads", "duration_days", "hydro_recovery_days", "recovery_observed",
               "reference_annual_precip_mm", "first_dry_temperature_c", "first_dry_vpd_kpa",
               "post_20ish_day_precip_mm"]
    events = pd.DataFrame.from_records(output, columns=columns)
    assert events.hydro_event_id.is_unique
    for kind, ix, cal in [("onset", "onset_idx", START), ("dry_start", "dry_idx", START),
                          ("first_minimum", "minimum_idx", START), ("last_drought_day", "stop_idx", END)]:
        idx = events[ix].to_numpy()
        selected = events.onset_idx.ge(0) if kind == "onset" else np.ones(len(idx), bool)
        if kind == "last_drought_day":
            idx = idx - 1
        events[kind] = pd.Series(date_strings(cal[np.maximum(idx, 0)])).where(selected)
    stop = np.r_[START, END[-1]+1]
    events["recovery_pentad_start"] = pd.Series(date_strings(stop[events.stop_idx])).where(
        events.recovery_observed)
    events["recovery_pentad_end"] = pd.Series(
        date_strings(END[np.minimum(events.stop_idx,len(END)-1)])).where(events.recovery_observed)
    events["reference"] = spec
    complete = np.isfinite(ranks).reshape(len(grid), len(YEARS), 73).all(axis=2)
    return events, complete


def frozen_identity(grid):
    cols = ["grid_id", "forest_map_year", "natural_eligible", "planted_eligible",
            "natural_mapped_area", "planted_mapped_area"]
    result = pd.concat([pq.ParquetFile(p).read(columns=cols, use_threads=False).to_pandas()
                        for p in sorted((BASE / "forest_grid_attributes").rglob("*.parquet"))])
    result = result[result.grid_id.isin(grid.grid_id)].set_index(["forest_map_year","grid_id"])
    if not result.index.is_unique or len(result) != len(grid)*7:
        raise ValueError("Frozen CVP key coverage changed")
    return result


def cvp_year(year):
    return 1990 + (year - 1991)//5*5


def exposure(events, complete, grid, identity):
    """Aggregate area-weighted monthly MPDD on complete grid-years by dated CVP map."""
    selected = events[events.status.eq("accepted")]
    monthly, annual = [], []
    for year in range(1991, 2015):
        year_start = int(days(f"{year}-01-01")); year_stop = int(days(f"{year+1}-01-01"))
        attrs = identity.loc[cvp_year(year)].reindex(grid.grid_id)
        ok = complete[:, year-YEARS[0]]
        intersect = selected[(selected.onset_idx < (year-YEARS[0]+1)*73)
                             & (selected.stop_idx > (year-YEARS[0])*73)]
        for drought in ("FD", "SD"):
            e = intersect[intersect.drought_type.eq(drought)]
            a = START[e.onset_idx.to_numpy()]
            b = END[e.stop_idx.to_numpy()-1]+1
            indexes = pd.Index(grid.grid_id).get_indexer(e.grid_id)
            starts = a >= year_start
            for metric in ("natural", "planted"):
                eligible = attrs[metric+"_eligible"].to_numpy(bool) & ok
                area = attrs[metric+"_mapped_area"].to_numpy()
                for region_name in ["national", *sorted(grid.region.unique())]:
                    mask = eligible & (True if region_name == "national" else grid.region.eq(region_name).to_numpy())
                    count = int(mask.sum())
                    if not count:
                        continue
                    belongs = mask[indexes]
                    started = belongs & starts
                    duration = e.duration_days.to_numpy()[started]
                    rec = e.hydro_recovery_days.to_numpy()[started]
                    annual.append((year, region_name, metric, drought, count, int(started.sum()),
                                   float(started.sum()/count*5),
                                   average(duration), average(rec)))
                    denom = area[mask].sum()
                    for month in range(1,13):
                        lo = int(days(dt.date(year, month, 1)))
                        hi = int(days(dt.date(year+(month==12), month%12+1, 1)))
                        overlap = np.maximum(0, np.minimum(b,hi)-np.maximum(a,lo))[belongs]
                        monthly.append((year, month, region_name, metric, drought, count,
                                        float(100*overlap.sum()/((hi-lo)*count)),
                                        float(100*np.dot(overlap,area[indexes[belongs]])/((hi-lo)*denom))))
    return (pd.DataFrame(annual, columns=["year","region","forest_type","drought_type","grid_years",
             "onsets","frequency_per_5_grid_years","mean_duration_days","mean_hydro_recovery_days"]),
            pd.DataFrame(monthly, columns=["year","month","region","forest_type","drought_type","grids",
             "mpdd_equal_grid_pct","mpdd_forest_area_weighted_pct"]))


def main(stage):
    require_frozen()
    grid = grids(stage)
    dest = ROOT / "runs" / stage / "tables"
    dest.mkdir(parents=True, exist_ok=True)
    matrix = read_pentads(grid)
    identity = frozen_identity(grid)
    parquet_atomic(grid, dest / "grid_cohort.parquet")
    for spec in ("fixed","historical"):
        events, complete = extract(grid, matrix, spec)
        name = "hydro_events" if spec == "fixed" else "hydro_events_historical_reference"
        parquet_atomic(events, dest / (name+".parquet"))
        counts, mpdd = exposure(events, complete, grid, identity)
        counts.to_csv(dest / f"hydro_exposure_{spec}.csv", index=False)
        mpdd.to_csv(dest / f"hydro_mpdd_{spec}.csv", index=False)
        print("HYDRO_EVENTS", stage, spec, events.status.value_counts().to_dict(), flush=True)
    json_atomic(dest / "hydro_complete.json", {"stage":stage,"grids":len(grid),
                "confirmation_rows_used":0,"hydro_years":[1981,2014]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["pilot","discovery"])
    main(parser.parse_args().stage)
