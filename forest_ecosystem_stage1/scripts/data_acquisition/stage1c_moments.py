"""Disjoint native supports: merge sufficient statistics, not tile means."""
import numpy as np
import pandas as pd
from shapely.geometry import box

KEYS=['grid_id','forest_type','forest_map_year']

def assert_disjoint_sources(sources):
    ids=[s['source_window_id'] for s in sources]
    if len(ids)!=len(set(ids)):raise ValueError('Repeated native source window')
    for i,a in enumerate(sources):
        for b in sources[i+1:]:
            if a['crs']!=b['crs']:raise ValueError('Source CRS differ')
            if box(*a['bounds']).intersection(box(*b['bounds'])).area>1e-3:
                raise ValueError('Overlapping native source supports')

def merge_moments(frames,prefix,sources):
    assert_disjoint_sources(sources)
    if len(frames)!=len(sources):raise ValueError('Source/frame correspondence missing')
    full=pd.concat(frames,ignore_index=True);rows=[]
    for key,g in full.groupby(KEYS,sort=True):
        target=g[prefix+'_target_area_m2'].to_numpy(float)
        if not np.allclose(target,target[0],rtol=0,atol=1e-4):raise ValueError('Inconsistent target forest area')
        r=dict(zip(KEYS,key));w=float(g.weight_sum.sum());sx=float(g.weighted_sum.sum());sx2=float(g.weighted_sum_of_squares.sum())
        if w>target[0]+max(1e-3,target[0]*1e-8):raise ValueError('Valid area exceeds target')
        r.update(weight_sum=w,weighted_sum=sx,weighted_sum_of_squares=sx2)
        r[prefix+'_weighted_mean']=sx/w if w else np.nan
        r[prefix+'_weighted_std']=np.sqrt(max(0,sx2/w-(sx/w)**2)) if w else np.nan
        r[prefix+'_target_area_m2']=target[0]
        r[prefix+'_valid_area_fraction']=w/target[0] if target[0] else np.nan
        for c in [prefix+'_valid_pixel_count',prefix+'_valid_area_m2','qa_rejected_pixel_count','source_supported_area_m2']:
            r[c]=g[c].sum()
        if r['source_supported_area_m2']>target[0]+max(1e-3,target[0]*1e-8):raise ValueError('Source supported area exceeds target')
        r['sufficient_valid_forest_area']=bool(target[0]>0 and w/target[0]>=.50)
        if 'evi_observation_doy_min' in g:
            good=g.weight_sum>0
            r['evi_observation_doy_min']=g.loc[good,'evi_observation_doy_min'].min()
            r['evi_observation_doy_max']=g.loc[good,'evi_observation_doy_max'].max()
            r['evi_observation_doy_mean']=float(np.dot(g.loc[good,'evi_observation_doy_mean'],g.loc[good,'weight_sum'])/w) if w else np.nan
        rows.append(r)
    return pd.DataFrame(rows)

def merge_pair(evi_frames,gpp_frames,sources):
    e=merge_moments(evi_frames,'evi',sources);g=merge_moments(gpp_frames,'gpp',sources)
    shared=['weight_sum','weighted_sum','weighted_sum_of_squares','qa_rejected_pixel_count','source_supported_area_m2','sufficient_valid_forest_area']
    e=e.rename(columns={c:'evi_'+c for c in shared});g=g.rename(columns={c:'gpp_'+c for c in shared})
    paired=e.merge(g,on=KEYS,validate='one_to_one')
    if not np.allclose(paired.evi_valid_area_m2,paired.gpp_valid_area_m2,rtol=0,atol=1e-6):raise ValueError('Different common support')
    return paired

def merge_burn(frames,sources):
    assert_disjoint_sources(sources)
    if len(frames)!=len(sources):raise ValueError('Source/frame correspondence missing')
    rows=[]
    for key,g in pd.concat(frames,ignore_index=True).groupby(KEYS,sort=True):
        target=g.target_area_m2.to_numpy(float)
        if not np.allclose(target,target[0],rtol=0,atol=1e-4):raise ValueError('Inconsistent target forest area')
        valid=float(g.valid_observed_area_m2.sum());burn=float(g.burned_area_sum_m2.sum())
        supported=float(g.source_supported_area_m2.sum())
        if valid>target[0]+1e-3 or supported>target[0]+1e-3 or burn>valid+1e-3:raise ValueError('Invalid burn support area')
        rows.append(dict(zip(KEYS,key))|dict(target_area_m2=target[0],valid_observed_area_m2=valid,
          burned_area_sum_m2=burn,burned_area_m2=burn if valid else np.nan,burned_fraction=burn/valid if valid else np.nan,
          unobserved_area_m2=max(0,target[0]-valid),source_supported_area_m2=supported,
          burn_doy_min=g.burn_doy_min.min(),burn_doy_max=g.burn_doy_max.max(),
          valid_pixel_count=int(g.valid_pixel_count.sum()),qa_rejected_pixel_count=int(g.qa_rejected_pixel_count.sum())))
    return pd.DataFrame(rows)
