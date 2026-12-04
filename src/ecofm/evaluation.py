import numpy as np
import pandas as pd
from .ecology import response_metrics
from .analysis import cluster_bootstrap

def scalar_metrics(y,p,mask):
    y,p=np.asarray(y,float),np.asarray(p,float)
    eligible=np.asarray(mask,bool)&np.isfinite(y)
    use=eligible&np.isfinite(p)
    n=int(use.sum()); total=int(eligible.sum())
    if not n: return {'mae':np.nan,'rmse':np.nan,'r2':np.nan,'n_values':0,'eligible_values':total,'coverage':0.}
    residual=p[use]-y[use]; denom=np.sum((y[use]-y[use].mean())**2)
    return {'mae':float(abs(residual).mean()),'rmse':float(np.sqrt(np.mean(residual**2))),'r2':float(1-np.sum(residual**2)/denom) if denom>0 else np.nan,'n_values':n,'eligible_values':total,'coverage':n/total if total else 0.}

def evaluate_predictions(inputs,targets,pred,model,cfg,train_extreme=None,aux=None):
    y=np.stack([t.future_evi[:,0] for t in targets]); mask=np.stack([t.future_mask[:,0] for t in targets]); b=np.stack([x.baseline for x in inputs])
    group_masks={'all':np.ones(len(inputs),bool),'event':np.array([bool(x.meta['event_id']) for x in inputs]),'non_event':np.array([not x.meta['event_id'] for x in inputs])}
    for ft in ['PF','NF']:
        for fd in ['FD','SD']: group_masks[f'{ft}_{fd}']=np.array([x.meta['forest_type']==ft and x.meta['fd_sd']==fd for x in inputs])
    if train_extreme is not None: group_masks['extreme']=np.array([x.meta['event_id']!='' and x.meta['min_percentile']<=train_extreme for x in inputs])
    rows=[]; per_window=[]
    for i,x in enumerate(inputs):
        row={'window_id':x.window_id,'model':model,'block_id':x.meta['block_id'],'sample_id':x.sample_id,'event_id':x.meta['event_id'],'split':x.meta['split'],**scalar_metrics(y[i],pred[i],mask[i])}
        anomaly_mask=mask[i]&np.isfinite(b[i])&(b[i]>.1)
        row['anomaly_mae']=scalar_metrics(np.divide(y[i],b[i],out=np.full_like(y[i],np.nan),where=anomaly_mask),np.divide(pred[i],b[i],out=np.full_like(pred[i],np.nan),where=anomaly_mask),anomaly_mask)['mae']
        if x.meta['event_id']:
            args=(b[i],x.dates[-len(b[i]):],x.meta['ends'],x.meta['event_start'],x.meta['water_end'])
            common=mask[i]&np.isfinite(pred[i])
            observed=response_metrics(y[i],*args,mask=common,growing=x.meta['growing'])
            predicted=response_metrics(pred[i],*args,mask=common,growing=x.meta['growing'])
            for m in ['loss_max','loss_cum']:
                row[m+'_error']=abs(predicted[m]-observed[m]); row[m+'_bias']=predicted[m]-observed[m]
            row['peak_timing_error_slots']=abs(predicted['peak_slot']-observed['peak_slot'])
            row['recovery_observed']=observed['censor_flag']; row['recovery_predicted']=predicted['censor_flag']
            row['recovery_interval_distance']=max(0,predicted['recovery_lower_days']-observed['recovery_upper_days'],observed['recovery_lower_days']-predicted['recovery_upper_days']) if observed['censor_flag']==predicted['censor_flag']=='recovered' else np.nan
        per_window.append(row)
    per=pd.DataFrame(per_window)
    for name,select in group_masks.items():
        summary={'model':model,'stratum':name,'split':inputs[0].meta['split'] if inputs else '', 'fold':inputs[0].meta['fold'] if inputs else '', 'seed':cfg['run']['seed'],'data_mode':cfg['run']['data_mode'],'status':'SYNTHETIC_SMOKE' if cfg['run']['data_mode']=='synthetic' else 'PASS','n_windows':int(select.sum()),'n_blocks':len(set(x.meta['block_id'] for x,ok in zip(inputs,select) if ok))}
        summary.update(scalar_metrics(y[select],pred[select],mask[select]))
        sub=per.loc[select]
        for m in ['mae','rmse','anomaly_mae','loss_max_error','loss_cum_error','loss_max_bias','loss_cum_bias','peak_timing_error_slots','recovery_interval_distance']:
            if m in sub: summary['macro_'+m]=float(sub[m].mean())
        summary['mae_sample_macro']=float(sub.groupby('sample_id').mae.mean().mean()) if len(sub) else np.nan
        summary['out_of_range_fraction']=float(((pred[select]<-.2)|(pred[select]>1)).mean()) if select.any() else np.nan
        if aux and 'q10' in aux and select.any():
            m=mask[select]&np.isfinite(y[select]); lo,hi=aux['q10'][select],aux['q90'][select]
            summary['q10_q90_coverage']=float(((y[select]>=lo)&(y[select]<=hi))[m].mean())
            summary['interval_width']=float((hi-lo)[m].mean())
            losses=[]
            for q,values in [(.1,lo),(.9,hi)]:
                err=y[select]-values; losses.append(np.maximum(q*err,(q-1)*err)[m].mean())
            summary['pinball_mean']=float(np.mean(losses))
        rows.append(summary)
    return pd.DataFrame(rows),per

def paired_improvement(base,other,cfg):
    merged=base.merge(other,on='window_id',suffixes=('_base','_other'))
    if 'event_id_base' in merged: merged=merged.loc[merged.event_id_base.ne('')]
    values=merged.mae_base-merged.mae_other
    return cluster_bootstrap(values,merged.block_id_base,cfg['analysis']['bootstrap_replicates'],cfg['run']['seed'])
