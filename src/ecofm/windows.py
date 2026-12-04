from dataclasses import dataclass, replace
import copy
import numpy as np
import pandas as pd
from .data import KNOWN,STATIC
from .ecology import frozen_baseline, history_features, growing_season, response_metrics
from .config import digest

@dataclass
class ModelInput:
    window_id: str
    sample_id: str
    origin: pd.Timestamp
    past_target: np.ndarray
    past_target_mask: np.ndarray
    past_only_cov: np.ndarray
    past_only_mask: np.ndarray
    known_cov: np.ndarray
    known_cov_mask: np.ndarray
    static_cov: np.ndarray
    static_mask: np.ndarray
    dates: list
    baseline: np.ndarray
    meta: dict

@dataclass
class ModelTarget:
    window_id: str
    future_evi: np.ndarray
    future_mask: np.ndarray

def temporal_split(origin,end):
    if origin>=pd.Timestamp('2001-01-01') and end<=pd.Timestamp('2013-01-01'):
        return 'train'
    if origin>=pd.Timestamp('2013-01-01') and end<=pd.Timestamp('2016-01-01'):
        return 'val'
    if origin>=pd.Timestamp('2016-01-01') and end<=pd.Timestamp('2021-01-01'):
        return 'test'
    return 'excluded'

def assign_event_groups(events,samples):
    events=events.copy()
    blocks=samples.drop_duplicates('grid_id').set_index('grid_id').block_id
    events['block_id']=events.grid_id.map(blocks)
    # Connected overlapping events only within a predefined spatial block.
    for block,idx in events.groupby('block_id').groups.items():
        g=events.loc[idx].sort_values('start')
        group=0; end=pd.Timestamp.min
        for i,row in g.iterrows():
            if row.start>=end:
                group+=1; end=row.end
            else:
                end=max(end,row.end)
            events.loc[i,'group_id']=f'{block}_cluster{group}'
    return events

def spatial_assignment(samples,seed=42,buffer_km=50,min_blocks=10):
    from pyproj import Geod
    blocks=sorted(samples.block_id.unique())
    if len(blocks)<min_blocks:
        return {}, {'status':'INSUFFICIENT_SUPPORT','blocks':len(blocks),'required':min_blocks}
    rng=np.random.default_rng(seed); rng.shuffle(blocks)
    ntest=max(1,round(.15*len(blocks))); nval=max(1,round(.15*len(blocks)))
    assignment={b:('test' if i<ntest else 'val' if i<ntest+nval else 'train') for i,b in enumerate(blocks)}
    # Distance to held-out block boundaries, not just sample centres.
    test= samples.loc[samples.block_id.isin(blocks[:ntest])].drop_duplicates('grid_id')
    dropped=[]; geod=Geod(ellps='WGS84')
    for row in samples.drop_duplicates('grid_id').itertuples():
        if assignment[row.block_id]!='train': continue
        for other in test.itertuples():
            if np.isfinite(row.lon) and np.isfinite(other.lon):
                lon0=np.floor(other.lon/2)*2; lat0=np.floor(other.lat/2)*2
                close_lon=np.clip(row.lon,lon0,lon0+2); close_lat=np.clip(row.lat,lat0,lat0+2)
                distance=geod.inv(row.lon,row.lat,close_lon,close_lat)[2]/1000
            else:
                distance=np.hypot(row.x_km-other.x_km,row.y_km-other.y_km)
            if distance<buffer_km:
                dropped.append(row.grid_id); break
    by_grid={r.grid_id:('excluded_buffer' if r.grid_id in dropped else assignment[r.block_id]) for r in samples.itertuples()}
    return by_grid,{'status':'PASS','blocks':len(blocks),'buffer_km':buffer_km,'excluded_grids':dropped,'block_assignment':assignment}

def make_input(s, sample, i, length, horizon, events, cfg):
    """Only this function constructs input. It never reads future vegetation/QA."""
    past=s.iloc[i-length:i]; future=s.iloc[i:i+horizon]
    both=s.iloc[i-length:i+horizon]
    origin=future.slot_start.iloc[0]
    annual=frozen_baseline(s,origin,list(range(1,24)),events,cfg['ecology']['baseline_min_years'])
    annual_b=annual.set_index('slot_of_year').baseline
    b=annual_b.reindex(future.slot_of_year).to_numpy()
    historical=history_features(s,origin,events,annual_b)
    baseline_id=digest({'sample':sample.sample_id,'origin':str(origin),'years':annual.years.tolist(),'baseline':annual.baseline.tolist()})[:20]
    wid=f'{sample.sample_id}_{origin:%Y%m%d}_L{length}'
    ev=events.loc[(events.start>=origin)&(events.start<future.slot_end_exclusive.iloc[0])]
    # A single fixed origin per hydrological event. Subsequent events remain labels.
    e=ev.iloc[0] if len(ev) else None
    meta={'grid_id':sample.grid_id,'forest_type':sample.forest_type,'block_id':sample.block_id,'climate_stratum':sample.climate_stratum,'season_slot':int(future.slot_of_year.iloc[0]),'response_end':future.slot_end_exclusive.iloc[-1],'baseline_id':baseline_id,'baseline_years':annual.years.tolist(),'growing':growing_season(b,annual.baseline).tolist(),'ends':future.slot_end_exclusive.tolist(),'slot_days':future.days_in_slot.tolist(),'history':historical,'event_id':str(e.hydro_event_id) if e is not None else '', 'group_id':str(e.group_id) if e is not None else f'{sample.block_id}_normal_{origin:%Y%m%d}','event_start':e.start if e is not None else origin,'water_end':e.water_recovery_date if e is not None else pd.NaT,'fd_sd':e.fd_sd if e is not None else 'non_event','rate':float(e.rate_pp_per_pentad) if e is not None else np.nan,'min_percentile':float(e.min_percentile) if e is not None else np.nan,'duration_days':float(e.duration_days) if e is not None else np.nan,'severity':float(e.severity_pp_days) if e is not None else np.nan,'data_mode':sample.data_mode,'lon':float(sample.lon),'lat':float(sample.lat)}
    known=both[KNOWN].to_numpy(float)
    past_t=s.loc[s.slot_end_exclusive<=origin].groupby('slot_of_year').t_c_mean.mean()
    meta['growing']=(np.asarray(meta['growing']) & (past_t.reindex(future.slot_of_year).to_numpy()>=5)).tolist()
    meta['pentad_profile']=list(e.pentad_profile) if e is not None and 'pentad_profile' in e else []
    meta['event_censored']=bool(e.censored) if e is not None else False
    static=np.array([sample.forest_code,sample.elevation_m,sample.slope_deg],float)
    return ModelInput(wid,sample.sample_id,origin,past[['evi']].to_numpy(),past[['evi_valid']].to_numpy(bool),past[['ndvi']].to_numpy(),past[['ndvi_valid']].to_numpy(bool),known,np.isfinite(known),static,np.isfinite(static),both.slot_start.tolist(),b,meta)

def build_windows(samples,series,events,cfg):
    length=cfg['model']['context_length']; horizon=cfg['model']['prediction_length']
    spatial=cfg['split']['protocol']=='spatial'
    fold='S' if spatial else 'T'
    assignment,sinfo=spatial_assignment(samples,cfg['run']['seed'],cfg['split']['spatial_buffer_km'],cfg['split']['minimum_blocks']) if spatial else ({},{})
    if spatial and sinfo['status']!='PASS':
        from .config import Blocked
        raise Blocked('Spatial protocol INSUFFICIENT_SUPPORT: fewer than required independent blocks')
    heldout_blocks=[k for k,v in sinfo.get('block_assignment',{}).items() if v!='train']
    inputs,targets,rows,eco,baseline_rows=[],[],[],[],[]
    counts={}
    for sample in samples.itertuples():
        s=series.loc[series.sample_id==sample.sample_id].sort_values('slot_start').reset_index(drop=True)
        ev=events.loc[events.grid_id==sample.grid_id]
        origins=set(range(69,len(s)-horizon+1,cfg['model']['train_stride_slots']))
        for e in ev.itertuples():
            matches=np.flatnonzero((s.slot_start<=e.start)&(s.slot_end_exclusive>e.start))
            if len(matches): origins.add(int(matches[0]))
        for i in sorted(origins):
            reason=''; origin=s.slot_start.iloc[i]
            if i<69 or i+horizon>len(s): reason='insufficient_common_history_or_horizon'
            elif sample.map_year>origin.year: reason='future_forest_map'
            else:
                end=s.slot_end_exclusive.iloc[i+horizon-1]
                split=assignment[sample.grid_id] if spatial else temporal_split(origin,end)
                if split=='excluded_buffer': reason='spatial_buffer'
                elif split=='excluded': reason='target_crosses_split'
                elif s.evi_valid.iloc[i-69:i].mean()<cfg['model']['min_history_coverage']: reason='history_QA'
                elif s.evi_valid.iloc[i:i+horizon].mean()<cfg['ecology']['min_target_coverage']: reason='target_QA'
                else:
                    crossing=ev.loc[(ev.start<end)&(ev.end>origin)]
                    if not spatial and any(temporal_split(e.start,e.end)!=split for e in crossing.itertuples()):
                        reason='shared_event_crosses_split'
            if reason:
                counts[reason]=counts.get(reason,0)+1; continue
            x=make_input(s,sample,i,length,horizon,ev,cfg)
            y=ModelTarget(x.window_id,s[['evi']].iloc[i:i+horizon].to_numpy(),s[['evi_valid']].iloc[i:i+horizon].to_numpy(bool))
            row={'window_id':x.window_id,'sample_id':sample.sample_id,'grid_id':sample.grid_id,'origin':origin,'context_start':s.slot_start.iloc[i-length],'target_end':end,'split':split,'fold':fold,'group_id':x.meta['group_id'],'block_id':sample.block_id,'event_id':x.meta['event_id'],'history_quality':float(x.past_target_mask.mean()),'target_quality':float(y.future_mask.mean()),'data_mode':sample.data_mode,'reason':'eligible'}
            x.meta.update(split=split,fold=fold)
            if spatial: x.meta['heldout_blocks']=heldout_blocks
            inputs.append(x); targets.append(y); rows.append(row)
            baseline_rows.append({'window_id':x.window_id,'baseline_id':x.meta['baseline_id'],'origin':origin,'baseline':x.baseline.tolist(),'years':x.meta['baseline_years'],'data_mode':sample.data_mode})
            if x.meta['event_id']:
                later=ev.loc[ev.start>x.meta['event_start'],'start']
                next_event=later.min() if len(later) else None
                metrics=response_metrics(y.future_evi[:,0],x.baseline,x.dates[-horizon:],x.meta['ends'],x.meta['event_start'],x.meta['water_end'],y.future_mask[:,0],x.meta['growing'],next_event,cfg['ecology']['recovery_ratio'])
                eco.append({**row,**metrics,**x.meta['history'],'eco_event_id':x.window_id,'hydro_event_id':x.meta['event_id'],'forest_type':sample.forest_type,'fd_sd':x.meta['fd_sd'],'onset_rate':x.meta['rate'],'min_percentile':x.meta['min_percentile'],'duration':x.meta['duration_days'],'climate_background':float(np.nanmean(x.known_cov[:length,1])),'season_sin':float(x.known_cov[length,8]),'next_event':next_event})
    manifest=pd.DataFrame(rows)
    # Budget cap chooses complete grid-origin PF/NF groups before fitting or inspection.
    selected=set()
    rng=np.random.default_rng(cfg['run']['seed'])
    for split,g in manifest.groupby('split'):
        budget=cfg['model'].get(f'max_{split}_windows',1000000)
        groups=list(g.groupby(['grid_id','origin']).groups.values())
        # Keep a pre-registered 75% event / 25% ordinary budget where possible.
        event_groups=[a for a in groups if g.loc[list(a),'event_id'].ne('').any()]
        normal_groups=[a for a in groups if not g.loc[list(a),'event_id'].ne('').any()]
        rng.shuffle(event_groups); rng.shuffle(normal_groups)
        ordered=event_groups[:int(.75*budget/2)]+normal_groups+event_groups[int(.75*budget/2):]
        used=0
        for group in ordered:
            if used+len(group)<=budget:
                selected.update(group); used+=len(group)
    for i in manifest.index:
        manifest.loc[i,'reason']='selected' if i in selected else 'budget_excluded'
    chosen=sorted(selected)
    return [inputs[i] for i in chosen],[targets[i] for i in chosen],manifest,pd.DataFrame(eco),pd.DataFrame(baseline_rows),counts

def audit_splits(manifest):
    used=manifest.loc[manifest.reason=='selected']
    if used.groupby('group_id').split.nunique().max()>1:
        raise AssertionError('Same event group crosses split')
    if used.groupby(['grid_id','origin']).split.nunique().max()>1:
        raise AssertionError('Same grid PF/NF crosses split')
    for r in used.itertuples():
        if getattr(r,'fold','T')=='T' and temporal_split(r.origin,r.target_end)!=r.split:
            raise AssertionError('Target crosses temporal split')
    if 'fold' in used and used.fold.eq('S').any() and used.groupby('block_id').split.nunique().max()>1:
        raise AssertionError('Spatial block crosses split')
    return {'status':'PASS','windows':len(used),'checks':['target_containment','event_groups','grid_pairing']}

def input_hash(x):
    from dataclasses import asdict
    d=asdict(x)
    for k,v in list(d.items()):
        if isinstance(v,np.ndarray): d[k]=v.tolist()
    return digest(d)
