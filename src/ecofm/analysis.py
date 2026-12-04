"""Event-level observations, paired/block uncertainty; no causal labels."""
import numpy as np
import pandas as pd

def cluster_bootstrap(values,groups,reps=500,seed=42):
    v=np.asarray(values,float); g=np.asarray(groups)
    mask=np.isfinite(v); v,g=v[mask],g[mask]
    unique=np.unique(g)
    if not len(v): return {'estimate':np.nan,'lower':np.nan,'upper':np.nan,'n':0,'blocks':0,'reliable':False}
    rng=np.random.default_rng(seed); estimates=[]
    for _ in range(reps):
        selected=rng.choice(unique,len(unique),replace=True)
        # Resample complete groups, preserving within-block paired/event dependence.
        estimates.append(np.mean(np.concatenate([v[g==k] for k in selected])))
    return {'estimate':float(v.mean()),'lower':float(np.quantile(estimates,.025)),'upper':float(np.quantile(estimates,.975)),'n':len(v),'blocks':len(unique),'reliable':len(unique)>=5 and len(v)>=30}

def smd(a,b):
    a,b=np.asarray(a,float),np.asarray(b,float)
    a,b=a[np.isfinite(a)],b[np.isfinite(b)]
    if min(len(a),len(b))<2: return np.nan
    denom=np.sqrt((a.var(ddof=1)+b.var(ddof=1))/2)
    return float((a.mean()-b.mean())/denom) if denom>0 else (0. if a.mean()==b.mean() else np.nan)

def observational_results(eco,cfg):
    mode=cfg['run']['data_mode']; status='SYNTHETIC_SMOKE' if mode=='synthetic' else 'PASS'
    rows=[]
    if eco.empty: return pd.DataFrame([{'analysis':'C1-C7','status':'INSUFFICIENT_SUPPORT','reason':'No eligible events','data_mode':mode}])
    for split,g in eco.groupby('split'):
        for metric in ['loss_cum','absolute_loss_cum','loss_max','resistance']:
            pivot=g.pivot_table(index=['hydro_event_id','block_id'],columns='forest_type',values=metric,aggfunc='first')
            if {'PF','NF'}.issubset(pivot.columns):
                pair=pivot.dropna(subset=['PF','NF'])
                b=cluster_bootstrap(pair.PF-pair.NF,pair.index.get_level_values('block_id'),cfg['analysis']['bootstrap_replicates'])
                rows.append({'analysis':'C2','split':split,'metric':metric,'contrast':'PF_minus_NF_same_hydro_event','status':status,**b,'raw_events':len(g),'data_mode':mode})
        for (typ,drought),sub in g.groupby(['forest_type','fd_sd']):
            rows.append({'analysis':'C3','split':split,'forest_type':typ,'fd_sd':drought,'metric':'recovery_censoring','status':status,'n':len(sub),'recovered':int(sub.censor_flag.eq('recovered').sum()),'right_or_uncertain':int((~sub.censor_flag.isin(['recovered','no_detectable_loss'])).sum()),'no_detectable_loss':int(sub.censor_flag.eq('no_detectable_loss').sum()),'median_gap_lower_recovered_only':sub.recovery_gap_lower.median(),'median_gap_upper_recovered_only':sub.recovery_gap_upper.median(),'blocks':sub.block_id.nunique(),'data_mode':mode})
        # Standardized, sparse predeclared regression; singular/underpowered designs rejected.
        for endpoint in ['loss_cum','absolute_loss_cum']:
            columns=['onset_rate','min_percentile','duration','anomaly_3m','prior_drought','season_sin','climate_background']
            sub=g.dropna(subset=columns+[endpoint]).copy()
            if len(sub)<30 or sub.block_id.nunique()<5:
                rows.append({'analysis':'C4_C6_C7','split':split,'metric':endpoint,'status':'INSUFFICIENT_SUPPORT','n':len(sub),'blocks':sub.block_id.nunique(),'reason':'<30 complete events or <5 independent blocks','data_mode':mode}); continue
            import statsmodels.api as sm
            from statsmodels.stats.outliers_influence import variance_inflation_factor
            X=sub[columns].copy(); sd=X.std(ddof=0); X=X.loc[:,sd>1e-10]
            X=(X-X.mean())/X.std(ddof=0)
            X['forest_PF']=sub.forest_type.eq('PF').astype(float)
            X['rate_x_history']=X.onset_rate*X.anomaly_3m
            X=sm.add_constant(X)
            rank=np.linalg.matrix_rank(X); condition=np.linalg.cond(X)
            if rank<X.shape[1] or condition>1000:
                rows.append({'analysis':'C4_C6_C7','split':split,'metric':endpoint,'status':'INSUFFICIENT_SUPPORT','reason':'rank deficiency or condition>1000','n':len(sub),'condition_number':condition,'data_mode':mode}); continue
            fit=sm.OLS(sub[endpoint],X).fit(cov_type='cluster',cov_kwds={'groups':sub.block_id})
            influence=fit.get_influence().cooks_distance[0]
            influential=int(np.argmax(influence))
            keep=np.arange(len(sub))!=influential
            sensitivity=np.linalg.lstsq(X.values[keep],sub[endpoint].values[keep],rcond=None)[0]
            # Block bootstrap coefficient intervals, distinct from predictive intervals.
            rng=np.random.default_rng(cfg['run']['seed']); blocks=sub.block_id.unique(); boot=[]
            for _ in range(cfg['analysis']['bootstrap_replicates']):
                idx=np.concatenate([np.flatnonzero(sub.block_id.to_numpy()==b) for b in rng.choice(blocks,len(blocks),replace=True)])
                bx=X.to_numpy()[idx]; by=sub[endpoint].to_numpy()[idx]
                if np.linalg.matrix_rank(bx)==bx.shape[1]: boot.append(np.linalg.lstsq(bx,by,rcond=None)[0])
            boot=np.array(boot)
            for j,name in enumerate(X.columns):
                if name=='const': continue
                rows.append({'analysis':'C4_C6_C7','split':split,'metric':endpoint,'contrast':name,'status':status,'estimate':float(fit.params[name]),'lower':float(np.quantile(boot[:,j],.025)) if len(boot) else np.nan,'upper':float(np.quantile(boot[:,j],.975)) if len(boot) else np.nan,'n':len(sub),'blocks':len(blocks),'vif':float(variance_inflation_factor(X.values,j)),'condition_number':condition,'residual_rmse':float(np.sqrt(np.mean(fit.resid**2))),'max_abs_residual':float(np.abs(fit.resid).max()),'max_cooks_distance':float(influence.max()),'drop_most_influential_coefficient':float(sensitivity[j]),'bootstrap_successes':len(boot),'data_mode':mode})
    return pd.DataFrame(rows)

def bh_fdr(pvalues):
    p=np.asarray(pvalues,float); result=np.full(len(p),np.nan); valid=np.flatnonzero(np.isfinite(p))
    order=valid[np.argsort(p[valid])]
    if len(order): result[order]=np.minimum(1,np.minimum.accumulate((p[order]*len(order)/np.arange(1,len(order)+1))[::-1])[::-1])
    return result
