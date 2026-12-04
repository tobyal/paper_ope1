"""Conditional trajectory contrasts, NOT identified causal interventions."""
from copy import deepcopy
import numpy as np
import pandas as pd
from .retrieval import key_groups,GROUPS
from .ecology import drought_events

def joint_key(x): return np.concatenate([key_groups(x)[g] for g in GROUPS])

class ScenarioSupport:
    def fit(self,train):
        if any(x.meta['split']!='train' for x in train): raise ValueError('Support must be fitted on train only')
        self.train=train
        a=np.stack([joint_key(x) for x in train])
        self.median=np.nanmedian(a,axis=0)
        self.scale=np.nanpercentile(a,75,axis=0)-np.nanpercentile(a,25,axis=0)
        self.active=np.isfinite(self.scale)&(self.scale>1e-8)
        self.scale=np.where(self.active,self.scale,1)
        self.z=(a-self.median)/self.scale
        distances=[]
        for i in range(len(a)):
            candidates=[]
            for j in range(len(a)):
                if i==j or train[i].meta['group_id']==train[j].meta['group_id']: continue
                valid=self.active&np.isfinite(self.z[i])&np.isfinite(self.z[j])
                if valid.sum()>=max(1,.75*self.active.sum()): candidates.append(np.sqrt(np.mean((self.z[i,valid]-self.z[j,valid])**2)))
            if candidates: distances.append(min(candidates))
        self.limit=float(np.quantile(distances,.95)) if distances else np.nan
        jump=np.stack([abs(x.known_cov[len(x.past_target),:8]-x.known_cov[len(x.past_target)-1,:8]) for x in train])
        self.jump_limit=np.nanquantile(jump,.99,axis=0)
        return self
    def validate(self,x,anchor):
        if not np.array_equal(x.static_cov,anchor.static_cov,equal_nan=True): return False,'changed_static',{}
        if x.dates!=anchor.dates or not np.array_equal(x.baseline,anchor.baseline,equal_nan=True): return False,'changed_dates_or_reference',{}
        L=len(x.past_target); f=x.known_cov
        if not np.isfinite(f).all(): return False,'missing_given_weather',{}
        if (f[:,0]<0).any() or (f[:,2]<0).any() or ((f[:,3:5]<0)|(f[:,3:5]>1)).any() or ((f[:,5:7]<0)|(f[:,5:7]>100)).any(): return False,'physical_range',{}
        jump=abs(f[L,:8]-f[L-1,:8])
        if (jump>self.jump_limit+1e-8).any(): return False,'boundary_jump_99pct',{'jump':jump.tolist(),'limit':self.jump_limit.tolist()}
        key=(joint_key(x)-self.median)/self.scale
        ds=[]
        for z in self.z:
            valid=self.active&np.isfinite(key)&np.isfinite(z)
            if valid.sum()>=max(1,.75*self.active.sum()): ds.append(float(np.sqrt(np.mean((key[valid]-z[valid])**2))))
        distance=min(ds) if ds else np.inf
        info={'joint_distance':distance,'joint_limit':self.limit}
        if not np.isfinite(self.limit) or distance>self.limit: return False,'joint_out_of_support',info
        return True,'',info

def state_thresholds(pool,cfg):
    groups={}
    for x in pool:
        key=(x.meta['forest_type'],x.meta['climate_stratum'],x.meta['season_slot'])
        val=x.meta['history'].get('anomaly_3m',np.nan)
        if np.isfinite(val): groups.setdefault(key,[]).append(val)
    result={}
    for k,v in groups.items():
        if len(v)>=cfg['scenarios']['min_state_stratum']:
            result[k]=np.quantile(v,[.25,.75])
    return result

def state_of(x,thresholds):
    key=(x.meta['forest_type'],x.meta['climate_stratum'],x.meta['season_slot'])
    v=x.meta['history'].get('anomaly_3m',np.nan)
    if key not in thresholds or not np.isfinite(v): return 'unknown'
    lo,hi=thresholds[key]
    return 'High' if v>=hi else 'Normal' if v>=lo else 'Low'

def match_for_science(anchor,pool,contrast,cfg,thresholds=None,desired=None):
    """Own fixed physical calipers; never use response or prediction-tuned distances."""
    selected=[]; rejects={}
    for donor in pool:
        reason=''
        if donor.meta['split']!='train' or donor.meta['response_end']>=anchor.origin: reason='not_historical_train'
        elif donor.meta['group_id']==anchor.meta['group_id']: reason='same_event'
        elif donor.meta['forest_type']!=anchor.meta['forest_type']: reason='forest_type'
        elif donor.meta['climate_stratum']!=anchor.meta['climate_stratum']: reason='climate_stratum'
        elif donor.meta['season_slot']!=anchor.meta['season_slot']: reason='strict_season_alignment'
        # Conservative transport rule: no cross-grid percentile transplantation.
        elif donor.meta['grid_id']!=anchor.meta['grid_id']: reason='cross_grid_reference_not_transportable'
        elif abs(donor.static_cov[1]-anchor.static_cov[1])>cfg['scenarios']['elevation_caliper_m']: reason='elevation'
        elif abs(donor.meta['min_percentile']-anchor.meta['min_percentile'])>cfg['scenarios']['min_percentile_caliper_pp']: reason='minimum_moisture'
        elif abs(donor.meta['duration_days']-anchor.meta['duration_days'])>5*cfg['scenarios']['duration_caliper_pentads']: reason='duration'
        elif contrast=='CF1' and donor.meta['fd_sd']!=(desired or ('SD' if anchor.meta['fd_sd']=='FD' else 'FD')): reason='drought_contrast'
        elif contrast=='CF2' and state_of(donor,thresholds or {})!=desired: reason='history_state'
        elif not np.isfinite(donor.meta['history'].get('anomaly_3m',np.nan)): reason='missing_history'
        if reason: rejects[reason]=rejects.get(reason,0)+1; continue
        climate=abs(np.nanmean(donor.known_cov[:,1])-np.nanmean(anchor.known_cov[:,1]))/5
        terrain=abs(donor.static_cov[1]-anchor.static_cov[1])/300
        history=abs(donor.meta['history']['anomaly_3m']-anchor.meta['history'].get('anomaly_3m',0))
        if contrast=='CF1' and history>.1: rejects['history_caliper']=rejects.get('history_caliper',0)+1; continue
        selected.append((climate+terrain+(history if contrast=='CF1' else 0),donor))
    return sorted(selected,key=lambda t:(t[0],t[1].window_id)),rejects

def construct(anchor,history=None,climate=None):
    x=deepcopy(anchor); L=len(x.past_target)
    changes=[]
    for donor in [history,climate]:
        if donor is not None and donor.meta['grid_id']!=anchor.meta['grid_id']: raise ValueError('Cross-grid percentile reference needs recomputation; rejected')
        if donor is not None and donor.meta['season_slot']!=anchor.meta['season_slot']: raise ValueError('Slot phase mismatch')
    if history is not None:
        x.past_target=history.past_target.copy(); x.past_target_mask=history.past_target_mask.copy()
        x.past_only_cov=history.past_only_cov.copy(); x.past_only_mask=history.past_only_mask.copy()
        x.known_cov[:L,:8]=history.known_cov[:L,:8]; x.known_cov_mask[:L,:8]=history.known_cov_mask[:L,:8]
        # History summaries are recomputed from the already audited coherent source
        # window. They do not include any source future response.
        x.meta['history']=deepcopy(history.meta['history'])
        changes+=['past_target','past_only_cov','past_weather_water','history_features']
    if climate is not None:
        if not np.array_equal(climate.known_cov[L:,10],anchor.known_cov[L:,10]): raise ValueError('Different actual slot lengths require daily reaggregation')
        x.known_cov[L:,:8]=climate.known_cov[L:,:8]; x.known_cov_mask[L:,:8]=climate.known_cov_mask[L:,:8]
        for key in ['fd_sd','rate','min_percentile','duration_days','severity','pentad_profile']:
            x.meta[key]=deepcopy(climate.meta[key])
        offset=anchor.origin-climate.origin
        x.meta['event_start']=climate.meta['event_start']+offset
        x.meta['water_end']=climate.meta['water_end']+offset if pd.notna(climate.meta['water_end']) else pd.NaT
        # Recheck the selected actual source pentad trajectory using the same event logic.
        profile=x.meta['pentad_profile']
        if profile:
            starts=pd.date_range('2001-01-01',periods=len(profile),freq='5D')
            p=pd.DataFrame({'grid_id':'check','start':starts,'end_exclusive':starts+pd.Timedelta(days=5),'n_days':5,'sm_percentile':profile})
            checked=drought_events(p)
            if checked.empty or checked.fd_sd.iloc[0]!=climate.meta['fd_sd']: raise ValueError('Source drought reclassification failed')
        changes+=['future_weather_water_joint_block','drought_descriptors']
    x.meta['allowed_changes']=changes
    x.meta['history_donor_id']=history.window_id if history is not None else ''
    x.meta['climate_donor_id']=climate.window_id if climate is not None else ''
    return x

def four_way(anchor,fast,slow,high,normal,support):
    if any(x is None for x in [fast,slow,high,normal]): return {},'missing_four_way_cell'
    if fast.meta['fd_sd']!='FD' or slow.meta['fd_sd']!='SD': return {},'invalid_fast_slow_cell'
    result={}
    for label,h,c in [('FH',high,fast),('FN',normal,fast),('SH',high,slow),('SN',normal,slow)]:
        try: x=construct(anchor,h,c)
        except ValueError as e: return {},str(e)
        ok,reason,_=support.validate(x,anchor)
        if not ok: return {},f'{label}:{reason}'
        result[label]=x
    return result,''

def interaction(outcomes):
    if set(outcomes)!={'FH','FN','SH','SN'} or not np.isfinite(list(outcomes.values())).all():
        return np.nan
    return (outcomes['FH']-outcomes['FN'])-(outcomes['SH']-outcomes['SN'])
