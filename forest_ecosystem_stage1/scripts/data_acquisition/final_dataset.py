"""Bounded read/join interface. Scientific readers require an accepted frozen version."""
import datetime as dt,json
from pathlib import Path
import pandas as pd,pyarrow.parquet as pq
from common import ROOT,META
from forest_spatial_index import map_year

BASE=ROOT/'data/processed/final_research_dataset_v1'
TABLES={'forest_grid_attributes','climate_daily','hydrology_pentad','ecological_timeseries','forest_annual_attributes','disturbance_history','sif_validation'}

def require_version(allow_partial_for_audit=False):
    path=META/'final_dataset_v1/dataset_version.json'
    if not path.exists():raise RuntimeError('Dataset acceptance metadata does not exist')
    version=json.loads(path.read_text())
    if not allow_partial_for_audit and (version.get('status')!='FINAL_DATASET_READY' or not version.get('frozen') or not version.get('final_acceptance_audit_complete')):
        raise RuntimeError('Scientific access requires FINAL_DATASET_READY, frozen=true and completed acceptance audit')
    return version

def iter_table(table,year=None,columns=None,grid_ids=None,allow_partial_for_audit=False,batch_size=65536):
    require_version(allow_partial_for_audit)
    if table not in TABLES:raise ValueError('Unknown logical table')
    allowed=set(pd.read_parquet(META/'final_dataset_v1/spatial_grid_registry.parquet',columns=['grid_id']).grid_id)
    if grid_ids is not None:allowed.intersection_update(grid_ids)
    for path in sorted((BASE/table).rglob('*.parquet')):
        if year is not None and table!='forest_grid_attributes' and f'year={year}' not in path.parts:continue
        schema=pq.read_schema(path).names
        requested=None if columns is None else list(dict.fromkeys(list(columns)+['grid_id']+(['forest_map_year'] if table=='forest_grid_attributes' else [])))
        for batch in pq.ParquetFile(path).iter_batches(batch_size=batch_size,columns=requested):
            frame=batch.to_pandas();frame=frame[frame.grid_id.isin(allowed)]
            if year is not None and table=='forest_grid_attributes':frame=frame[frame.forest_map_year==map_year(year)]
            if columns is not None:frame=frame[list(columns)]
            if len(frame):yield frame

def assert_historical_identity(frame):
    if not {'date','forest_map_year'}.issubset(frame):raise ValueError('Observation date and forest identity are required')
    expected=pd.to_datetime(frame.date).dt.year.map(map_year)
    if not frame.forest_map_year.eq(expected).all():raise ValueError('Future or incorrect forest identity')

def attach_annual_attributes(observations,allow_partial_for_audit=False):
    require_version(allow_partial_for_audit);assert_historical_identity(observations)
    keys=['grid_id','forest_type','forest_map_year'];parts=[]
    for year,obs in observations.groupby(pd.to_datetime(observations.date).dt.year,sort=True):
        fy=map_year(int(year));merged=obs.copy()
        for kind,path in [('landcover',BASE/'forest_annual_attributes'/f'year={year}'/'landcover.parquet'),
                          ('terrain',BASE/'forest_annual_attributes/terrain'/f'forest_map_year={fy}'/'terrain.parquet')]:
            if not path.exists():
                if not allow_partial_for_audit:raise RuntimeError('Accepted dataset is missing '+kind)
                merged[kind+'_processing_status']='NOT_YET_PROCESSED';continue
            attributes=pd.read_parquet(path)
            if attributes.duplicated(keys).any():raise ValueError('Annual attribute key is not unique')
            retained=keys+[c for c in attributes if c not in merged and c not in ['date','period_start','period_end']]
            merged=merged.merge(attributes[retained],on=keys,how='left',validate='many_to_one',indicator='_attribute_join')
            merged[kind+'_processing_status']=merged.pop('_attribute_join').astype(str)
        if len(merged)!=len(obs):raise ValueError('Annual join multiplied observations')
        parts.append(merged)
    return pd.concat(parts,ignore_index=True) if parts else observations.copy()

def interval_links(ecological_periods,sif_periods,strict_source_bounds=True):
    """Temporal links only: never creates independent forest-specific SIF values."""
    ecol=ecological_periods[['date','period_start','period_end']].drop_duplicates()
    if ecol.date.duplicated().any():raise ValueError('Ecological date has conflicting time supports')
    sif=sif_periods.copy()
    if strict_source_bounds:
        if 'year_end_source_bound_not_explicit' not in sif:raise ValueError('SIF source-bound status is required')
        sif=sif[~sif.year_end_source_bound_not_explicit]
    rows=[]
    for s in sif.drop_duplicates('date').itertuples():
        ss=dt.date.fromisoformat(str(s.period_start));se=dt.date.fromisoformat(str(s.period_end))
        for e in ecol.itertuples():
            start=max(ss,dt.date.fromisoformat(str(e.period_start)));end=min(se,dt.date.fromisoformat(str(e.period_end)))
            if end>=start:rows.append({'ecological_date':e.date,'sif_date':s.date,'overlap_start':str(start),'overlap_end':str(end),'overlap_days':(end-start).days+1,'forest_specific_observation':False})
    return pd.DataFrame(rows)
