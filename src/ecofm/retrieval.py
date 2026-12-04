"""Response-free keys; fold/event/time filtering happens before ranking."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from .config import digest

GROUPS=['climate','drought','history','environment']

def key_groups(x):
    L=len(x.past_target); f=x.known_cov[L:]
    hist=x.meta['history']
    return {
        'climate':np.array([np.nanmean(f[:,i]) for i in [0,1,2]],float),
        'drought':np.array([np.nanmin(f[:,6]),np.nanmean(f[:,5]),np.nanmax(f[:,7]),np.nansum(np.maximum(0,20-f[:,5])*f[:,10])]),
        'history':np.array([hist.get(k,np.nan) for k in ['anomaly_3m','anomaly_6m','pre_mm_sum_3m','vpd_kpa_mean_3m','sm_pct_mean_3m','prior_drought']],float),
        'environment':np.asarray(x.static_cov[1:],float),
    }

def safe_reason(q,d):
    if d.meta.get('split')!='train' or d.meta.get('fold')!=q.meta.get('fold'): return 'fold_or_not_train'
    if d.window_id==q.window_id: return 'self'
    if d.meta['event_id']==q.meta['event_id'] or d.meta['group_id']==q.meta['group_id']: return 'same_event_group'
    if d.meta['response_end']>=q.origin: return 'future_or_overlap'
    if q.meta.get('fold') in ['S','ST'] and d.meta['block_id'] in q.meta.get('heldout_blocks',[]): return 'heldout_block'
    if d.meta.get('buffer_excluded',False): return 'spatial_buffer'
    if d.meta['forest_type']!=q.meta['forest_type']: return 'forest_type'
    delta=abs(d.meta['season_slot']-q.meta['season_slot'])
    if min(delta,23-delta)>2: return 'season'
    if d.meta['climate_stratum']!=q.meta['climate_stratum']: return 'climate_stratum'
    return ''

@dataclass
class Donor:
    input: object
    anomaly: np.ndarray
    mask: np.ndarray

class EcoRAG:
    def __init__(self,cfg): self.cfg=cfg; self.audit=[]
    def fit(self,inputs,targets):
        if any(x.meta['split']!='train' for x in inputs): raise ValueError('Retrieval fit must be train-only')
        self.train_ids=[x.window_id for x in inputs]
        self.donors=[]; self.scale={}
        for group in GROUPS:
            a=np.stack([key_groups(x)[group] for x in inputs])
            med=np.nanmedian(a,axis=0); iqr=np.nanpercentile(a,75,axis=0)-np.nanpercentile(a,25,axis=0)
            active=np.isfinite(med)&np.isfinite(iqr)&(iqr>1e-8)
            self.scale[group]=(med,np.where(active,iqr,1),active)
        for x,y in zip(inputs,targets):
            if not x.meta['event_id'] or x.meta.get('event_censored',False): continue
            ok=y.future_mask[:,0]&np.isfinite(y.future_evi[:,0])&np.isfinite(x.baseline)&(x.baseline>.1)&np.asarray(x.meta['growing'])
            if ok.mean()<.75: continue
            anomaly=np.divide(y.future_evi[:,0],x.baseline,out=np.full(len(x.baseline),np.nan),where=ok)-1
            self.donors.append(Donor(x,anomaly,ok))
        nearest=[]
        for donor in self.donors:
            vals=[]
            for other in self.donors:
                if not safe_reason(donor.input,other.input):
                    distances=self.distance(donor.input,other.input)
                    if np.isfinite(list(distances.values())).all(): vals.append(self.combine(distances))
            if vals: nearest.append(min(vals))
        self.threshold=float(np.quantile(nearest,self.cfg['retrieval']['support_train_distance_quantile'])) if nearest else np.nan
        self.calibration_count=len(nearest)
        return self
    def distance(self,q,d):
        result={}; a,b=key_groups(q),key_groups(d)
        for group in GROUPS:
            med,scale,active=self.scale[group]
            valid=np.isfinite(a[group])&np.isfinite(b[group])&active
            if not active.any(): result[group]=0.; continue
            if valid.sum()<max(1,int(np.ceil(.75*active.sum()))): result[group]=np.inf; continue
            result[group]=float(np.sqrt(np.mean(((a[group][valid]-b[group][valid])/scale[valid])**2)))
        return result
    def combine(self,distances,mode='full'):
        weights=self.cfg['retrieval']['weights'].copy()
        if mode=='minus_history': weights['history']=0
        if mode=='minus_drought': weights['drought']=0
        if mode=='minus_environment': weights['climate']=weights['environment']=0
        return sum(weights[g]*distances[g] for g in GROUPS if weights[g]>0)/sum(weights.values())
    def retrieve_for_prediction(self,q,mode='full',top_k=None):
        top_k=top_k or self.cfg['retrieval']['k']
        candidates=[]; log=[]
        if not q.meta['event_id']:
            self.audit.append({'query_id':q.window_id,'donor_id':'','mode':mode,'reason':'non_event_fallback','selected':False})
            return [],np.array([]),{'status':'UNSUPPORTED','reason':'non_event','candidate_count':0}
        rng=np.random.default_rng(int(digest(q.window_id)[:8],16)+self.cfg['run']['seed'])
        for donor in self.donors:
            d=donor.input; reason=safe_reason(q,d); ds={}
            if not reason:
                ds=self.distance(q,d)
                if not np.isfinite(list(ds.values())).all(): reason='missing_key_features'
                elif max(ds.values())>self.cfg['retrieval']['group_caliper']: reason='group_caliper'
                elif not np.isfinite(self.threshold) or self.combine(ds)>self.threshold: reason='train_support_distance'
            row={'query_id':q.window_id,'donor_id':d.window_id,'mode':mode,'reason':reason or 'eligible','selected':False,'weight':0.,**{f'd_{k}':v for k,v in ds.items()}}
            if not reason:
                rank=self.combine(ds,mode)
                if mode=='random': rank=float(rng.random())
                if mode=='sequence':
                    mask=q.past_target_mask[:,0]&d.past_target_mask[:,0]&np.isfinite(q.past_target[:,0])&np.isfinite(d.past_target[:,0])
                    if mask.mean()<.7: row['reason']='insufficient_sequence'; log.append(row); continue
                    rank=float(np.sqrt(np.mean((q.past_target[mask,0]-d.past_target[mask,0])**2)))
                candidates.append((rank,donor,len(log),self.combine(ds)))
                row['rank_distance']=rank
            log.append(row)
        candidates.sort(key=lambda a:(a[0],a[1].input.window_id))
        selected=candidates[:top_k]
        minimum=self.cfg['retrieval']['min_donors']
        if len(selected)<minimum:
            self.audit.extend(log)
            self.audit.append({'query_id':q.window_id,'donor_id':'','mode':mode,'reason':'insufficient_donors','selected':False,'candidate_count':len(candidates)})
            return [],np.array([]),{'status':'UNSUPPORTED','reason':'insufficient_donors','candidate_count':len(candidates)}
        # Random retrieval uses equal weights; sequence uses its own target-free distances.
        distances=np.array([c[0] for c in selected]); logits=-distances/self.cfg['retrieval']['tau']
        weights=np.ones(len(selected))/len(selected) if mode=='random' else np.exp(logits-logits.max())/np.exp(logits-logits.max()).sum()
        ess=float(1/(weights**2).sum())
        for c,w in zip(selected,weights): log[c[2]].update(selected=True,weight=float(w),ess=ess,support_threshold=self.threshold)
        self.audit.extend(log)
        return [c[1] for c in selected],weights,{'status':'PASS','candidate_count':len(candidates),'ess':ess,'k':len(selected)}
    def predict(self,inputs,base,lam,mode='full'):
        output=[]; support=[]
        for q,fm in zip(inputs,base):
            donors,weights,info=self.retrieve_for_prediction(q,mode)
            pred,mask=fuse(q.baseline,fm,donors,weights,lam,self.cfg['retrieval']['min_donors'])
            output.append(pred); support.append(mask)
        return np.stack(output),np.stack(support)

def fuse(baseline,fm,donors,weights,lam,minimum=3):
    fm=np.asarray(fm,float); b=np.asarray(baseline,float)
    if lam==0 or len(donors)<minimum: return fm.copy(),np.zeros(len(fm),bool)
    mask=np.stack([d.mask for d in donors]); a=np.stack([d.anomaly for d in donors])
    w=np.asarray(weights)[:,None]*mask
    total=w.sum(axis=0)
    ess=np.divide(total**2,(w**2).sum(axis=0),out=np.zeros(len(fm)),where=(w**2).sum(axis=0)>0)
    supported=(mask.sum(axis=0)>=minimum)&(total>0)&(ess>=2)&np.isfinite(b)&(b>.1)
    rag=np.divide(np.nansum(w*a,axis=0),total,out=np.zeros(len(fm)),where=total>0)
    out=fm.copy()
    # Algebraically equivalent anomaly-space fusion; no hidden baseline refitting.
    out[supported]=(1-lam)*fm[supported]+lam*b[supported]*(1+rag[supported])
    return out,supported

def donor_audit(rag):
    for row in rag.audit:
        if row.get('selected') and row['reason']!='eligible': raise AssertionError('Ineligible donor selected')
    return {'status':'PASS','selected_records':sum(bool(r.get('selected')) for r in rag.audit),'train_library_size':len(rag.donors),'threshold':rag.threshold if np.isfinite(rag.threshold) else None,'threshold_training_queries':rag.calibration_count}
