"""Explicit pentad conventions and interval-censored canopy greenness responses."""
import numpy as np
import pandas as pd
from .config import digest

EVENT_COLUMNS = ["hydro_event_id","grid_id","start","first_min_date","water_recovery_date","end","rate_pp_per_pentad","min_percentile","duration_days","severity_pp_days","fd_sd","censored","group_id"]

def drought_events(pentads, minimum=4, rate_threshold=5, rate_definition="threshold40"):
    rows = []
    for grid,g in pentads.groupby("grid_id"):
        g = g.sort_values("start").reset_index(drop=True)
        p = g.sm_percentile.to_numpy()
        onset = low = first_min = last_above = None
        def emit(stop, censored, reason):
            nonlocal onset, low, first_min
            if onset is None or low is None or stop-onset < minimum:
                return
            segment = p[onset:stop]
            if first_min is None:
                m = onset + int(np.nanargmin(segment))
            else:
                m = first_min
            rate = (40-p[m])/(m-onset+1)
            if rate_definition == "last_above40":
                rate = (p[onset-1]-p[m])/(m-onset+1)
            start = g.start.iloc[onset]
            end = g.start.iloc[stop] if stop < len(g) else g.end_exclusive.iloc[-1]
            eid = f"{grid}_{start:%Y%m%d}"
            rows.append({"hydro_event_id":eid,"grid_id":grid,"start":start,"first_min_date":g.start.iloc[m],"first_min_confirmed":first_min is not None,"water_recovery_date":pd.NaT if censored else end,"end":end,"rate_pp_per_pentad":rate,"last_above_rate":(p[onset-1]-p[m])/(m-onset+1),"min_percentile":float(np.nanmin(segment)),"first_min_percentile":float(p[m]),"duration_days":(end-start).days,"severity_pp_days":float(np.sum(np.maximum(0,20-segment)*g.n_days.iloc[onset:stop].values)),"intensity_pp":float(20-np.nanmin(segment)),"fd_sd":"FD" if rate>=rate_threshold else "SD","censored":censored,"censor_reason":reason,"group_id":eid,"pentad_profile":p[max(0,onset-1):min(len(p),stop+1)].tolist(),"data_mode":g.data_mode.iloc[0] if "data_mode" in g else "synthetic"})
        for i,value in enumerate(p):
            # Never cross a gap in the calendar or missing observations.
            gap = i>0 and g.start.iloc[i] != g.end_exclusive.iloc[i-1]
            if gap or not np.isfinite(value):
                emit(i,True,"calendar_gap" if gap else "missing")
                onset=low=first_min=last_above=None
                if not np.isfinite(value):
                    continue
            if onset is None:
                if value > 40:
                    last_above=i
                elif last_above == i-1:
                    onset=i
                    low=i if value<=20 else None
                continue
            if low is None:
                if value>40:
                    onset=first_min=None
                    last_above=i
                elif value<=20:
                    low=i
                continue
            if i>low and value>p[i-1]:
                if first_min is None:
                    # First local minimum, platform ties choose first occurrence.
                    m=i-1
                    while m>low and p[m-1]==p[m]:
                        m-=1
                    first_min=m
                if value>=20:
                    emit(i,False,"")
                    onset=low=first_min=None
                    last_above=i if value>40 else None
        emit(len(g),True,"series_end")
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=EVENT_COLUMNS)

def monthly_mpdd(events, valid_daily):
    rows=[]
    for grid,days in valid_daily.groupby("grid_id"):
        d=days.set_index("date").sm_0_100.notna()
        for month,mask in d.groupby(d.index.to_period("M")):
            dates=mask.index
            full=mask.sum()==month.days_in_month and len(mask)==month.days_in_month
            for typ in ["FD","SD"]:
                used=np.zeros(len(dates),bool)
                for e in events.loc[(events.grid_id==grid)&(events.fd_sd==typ)].itertuples():
                    used |= (dates>=e.start)&(dates<e.end)
                rows.append({"grid_id":grid,"month":str(month),"fd_sd":typ,"mpdd":100*used.sum()/month.days_in_month if full else np.nan,"valid_days":int(mask.sum()),"drought_days":int(used.sum()),"coverage":float(mask.sum()/month.days_in_month)})
    return pd.DataFrame(rows)

def frozen_baseline(series, origin, future_slots, events, minimum_years=3):
    past=series.loc[(series.slot_end_exclusive<=origin)&series.evi_valid].copy()
    # Do not use an event's later confirmation/recovery to classify a historical slot.
    known=events.loc[events.end<=origin]
    clean=np.ones(len(past),bool)
    for e in known.itertuples():
        clean &= ~((past.slot_start<e.end)&(past.slot_end_exclusive>e.start))
    past=past.loc[clean]
    out=[]
    for slot in future_slots:
        g=past.loc[past.slot_of_year==slot]
        years=sorted(g.year.unique().tolist())
        out.append({"slot_of_year":int(slot),"baseline":float(g.evi.median()) if len(years)>=minimum_years else np.nan,"years":",".join(map(str,years)),"n_years":len(years),"n_obs":len(g),"baseline_source":"own_origin_past_non_drought","origin":origin})
    return pd.DataFrame(out)

def growing_season(base, climatology=None):
    b=np.asarray(base,float)
    all_b=np.asarray(climatology if climatology is not None else base,float)
    good=all_b[np.isfinite(all_b)]
    if not len(good):
        return np.zeros(len(b),bool)
    lo,hi=good.min(),good.max()
    threshold=.15 if hi-lo<.05 else max(.15,lo+.2*(hi-lo))
    return np.isfinite(b)&(b>=threshold)

def response_metrics(values, baseline, starts, ends, event_start, water_end, mask=None, growing=None, next_event=None, recovery_ratio=.9, detection=.1, min_coverage=.75):
    v,b=np.asarray(values,float),np.asarray(baseline,float)
    starts,ends=pd.DatetimeIndex(starts),pd.DatetimeIndex(ends)
    days=(ends-starts).days.to_numpy()
    valid=np.isfinite(v)&np.isfinite(b)&(b>.1)
    if mask is not None:
        valid &= np.asarray(mask,bool)
    growth=np.ones(len(v),bool) if growing is None else np.asarray(growing,bool)
    valid &= growth
    ratio=np.divide(v,b,out=np.full_like(v,np.nan),where=valid)
    anomaly=ratio-1
    cover=days[valid].sum()/days.sum() if days.sum() else 0
    event_end=pd.Timestamp(water_end) if pd.notna(water_end) else ends[-1]
    event_mask=(starts<event_end)&(ends>pd.Timestamp(event_start))&valid
    # Peak response includes at most two complete post-water-recovery composite slots.
    after=np.flatnonzero(starts>=event_end)
    peak_stop=min(len(v),int(after[0])+2) if len(after) else len(v)
    peak_mask=valid&(np.arange(len(v))<peak_stop)
    if next_event is not None and pd.notna(next_event):
        peak_mask &= starts<pd.Timestamp(next_event)
    result={"resistance":float(np.nanmin(ratio[event_mask])) if event_mask.any() else np.nan,"loss_max":float(np.max(np.maximum(0,-anomaly[peak_mask]))) if peak_mask.any() else np.nan,"loss_cum":float(np.sum(np.maximum(0,-anomaly[valid])*days[valid])) if cover>=min_coverage else np.nan,"absolute_loss_cum":float(np.sum(np.maximum(0,b[valid]-v[valid])*days[valid])) if cover>=min_coverage else np.nan,"coverage":float(cover),"valid_days":int(days[valid].sum()),"missing_fraction":float(1-valid.mean()),"censor_flag":"no_observation","recovery_lower_days":np.nan,"recovery_upper_days":np.nan,"recovery_gap_lower":np.nan,"recovery_gap_upper":np.nan,"peak_slot":np.nan,"peak_date":pd.NaT,"compound_event":bool(next_event is not None and pd.notna(next_event) and next_event<ends[-1])}
    if not peak_mask.any():
        return result
    peak=int(np.nanargmin(np.where(peak_mask,ratio,np.nan)))
    result.update(peak_slot=peak,peak_date=starts[peak])
    if ratio[peak]>1-detection:
        result["censor_flag"]="no_detectable_loss"
        return result
    result["censor_flag"]="right_censored"
    for i in range(peak+1,len(v)-1):
        if next_event is not None and pd.notna(next_event) and ends[i+1]>next_event:
            result["censor_flag"]="competing_drought"
            break
        if not growth[i]:
            result["censor_flag"]="dormant_interval_uncertain"
            break
        if not valid[i]:
            result["censor_flag"]="missing_interval_uncertain"
            # Do not infer first recovery later than an unobserved possible recovery.
            break
        if valid[i+1] and starts[i+1]==ends[i] and ratio[i]>=recovery_ratio and ratio[i+1]>=recovery_ratio:
            result.update(censor_flag="recovered",recovery_lower_days=(starts[i]-starts[peak]).days,recovery_upper_days=(ends[i]-starts[peak]).days,recovery_gap_lower=(starts[i]-event_end).days if pd.notna(water_end) else np.nan,recovery_gap_upper=(ends[i]-event_end).days if pd.notna(water_end) else np.nan)
            break
    return result

def history_features(series,origin,events,baseline_annual):
    past=series.loc[series.slot_end_exclusive<=origin]
    feat={}
    for months in [1,3,6,12,36]:
        p=past.loc[past.slot_start>=origin-pd.DateOffset(months=months)]
        b=baseline_annual.reindex(p.slot_of_year).to_numpy()
        ok=p.evi_valid.to_numpy()&np.isfinite(b)&(b>.1)
        feat[f"evi_{months}m"]=float(p.evi.mean()) if len(p) else np.nan
        feat[f"anomaly_{months}m"]=float(np.mean(p.evi.to_numpy()[ok]/b[ok]-1)) if ok.any() else np.nan
        for field in ["pre_mm_sum","vpd_kpa_mean","sm_pct_mean"]:
            feat[f"{field}_{months}m"]=float(p[field].mean()) if len(p) else np.nan
    done=events.loc[events.end<origin]
    feat["prior_drought"]=len(done.loc[done.start>=origin-pd.DateOffset(months=36)])
    feat["prior_deficit"]=float(done.loc[done.start>=origin-pd.DateOffset(months=36),"severity_pp_days"].sum())
    feat["days_since_drought"]=float((origin-done.end.max()).days) if len(done) else np.nan
    return feat
