from pathlib import Path
import copy,json,logging,os,pickle,shutil,subprocess,sys,time,traceback,datetime
import numpy as np
import pandas as pd
import yaml
from .config import ROOT,Blocked,digest,write_json
from . import data,ecology,windows,models,retrieval,scenarios,analysis,evaluation,acquisition

STAGES=['preflight','acquire','prepare','events','split','fit','retrieve','scenario','evaluate','report']

def clean(value):
    if isinstance(value,dict): return {str(k):clean(v) for k,v in value.items()}
    if isinstance(value,(list,tuple,np.ndarray)): return [clean(v) for v in value]
    if isinstance(value,(np.floating,float)): return float(value) if np.isfinite(value) else None
    if isinstance(value,np.integer): return int(value)
    return value

class Pipeline:
    def __init__(self,cfg,resume=True):
        self.cfg=cfg; self.mode=cfg['run']['data_mode']; self.resume=resume
        code={str(p.relative_to(ROOT)):digest(p) for folder in ['src','scripts'] for p in sorted((ROOT/folder).rglob('*.py'))}
        raw={str(p.relative_to(ROOT)):digest(p) for p in sorted((ROOT/'data/processed/real').glob('*.parquet'))} if self.mode=='real' else {}
        self.cache_key=digest({'config':cfg,'code':code,'real_input_hashes':raw,'checkpoint':(ROOT/'weights/moirai-1.1-R-small/revision.txt').read_text() if (ROOT/'weights/moirai-1.1-R-small/revision.txt').exists() else None})
        self.run_id=cfg['run']['run_id']+'_'+self.cache_key[:8]
        self.folder=ROOT/'artifacts'/self.mode/self.run_id
        for d in ['logs','data','checkpoints','predictions','retrieval','scenarios','tables','reports']: (self.folder/d).mkdir(parents=True,exist_ok=True)
        (ROOT/'reports').mkdir(exist_ok=True)
        (ROOT/f'reports/latest_{self.mode}.txt').write_text(str(self.folder))
        logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[logging.FileHandler(self.folder/'logs/run.log'),logging.StreamHandler(sys.stdout)],force=True)
        self.log=logging.getLogger('ecofm')
        mpath=self.folder/'manifest.json'
        self.manifest=json.loads(mpath.read_text()) if mpath.exists() else {'run_id':self.run_id,'data_mode':self.mode,'cache_key':self.cache_key,'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'client_date':'2026-12-05','config_hash':digest(cfg),'code_hashes':code,'real_input_hashes':raw,'fold':'T','seed':cfg['run']['seed'],'actual_commands':[],'stages':{},'artifact_status':{},'scientific_claims_permitted':False}
        self.manifest['actual_commands'].append(' '.join(sys.argv))
        (self.folder/'config_resolved.yaml').write_text(yaml.safe_dump(cfg,allow_unicode=True,sort_keys=False))
        self.save_manifest()
    def save_manifest(self): write_json(self.folder/'manifest.json',clean(self.manifest))
    def save(self,name,obj):
        with (self.folder/(name+'.pkl')).open('wb') as f: pickle.dump(obj,f)
    def load(self,name):
        with (self.folder/(name+'.pkl')).open('rb') as f: return pickle.load(f)
    def table(self,name,df,section='data'):
        df=df.copy(); df['run_id']=self.run_id
        if 'data_mode' not in df: df['data_mode']=self.mode
        path=self.folder/section/name
        if path.suffix=='.parquet': df.to_parquet(path,index=False)
        else: df.to_csv(path,index=False)
        self.manifest['artifact_status'][str(path.relative_to(self.folder))]={'status':'PASS','rows':len(df),'sha256':digest(path)}
    def stage(self,name):
        existing=self.manifest['stages'].get(name,{})
        if self.resume and existing.get('status') in ['PASS','SYNTHETIC_SMOKE']:
            self.log.info('RESUME %s cache=%s',name,self.cache_key[:12]); return True
        started=time.perf_counter(); self.log.info('START %s data_mode=%s',name,self.mode)
        try:
            getattr(self,'do_'+name)()
            status='SYNTHETIC_SMOKE' if self.mode=='synthetic' and name not in ['preflight','acquire','report'] else 'PASS'
            record={'status':status,'elapsed_seconds':time.perf_counter()-started}
        except Blocked as e:
            record={'status':'BLOCKED','reason':str(e),'elapsed_seconds':time.perf_counter()-started}
            self.log.warning('BLOCKED %s: %s',name,e)
        except Exception as e:
            record={'status':'FAILED','reason':f'{type(e).__name__}: {e}','elapsed_seconds':time.perf_counter()-started}
            self.log.exception('FAILED %s',name)
            (self.folder/f'logs/{name}_failed.log').write_text(traceback.format_exc())
        self.manifest['stages'][name]=record; self.save_manifest(); self.log.info('END %s %s %.2fs',name,record['status'],record['elapsed_seconds'])
        return record['status'] in ['PASS','SYNTHETIC_SMOKE']
    def do_preflight(self):
        self.manifest['environment']=acquisition.preflight(self.folder/'data',self.cfg)
        if self.mode=='synthetic':
            self.manifest['synthetic_formula']='Seeded virtual grid; seasonal soil baseline + Gaussian reference variability; predetermined biennial FD/SD percentile pulses; canopy anomaly lag=.6*lag+.8*previous stress; EVI=(.43+.10*sin)*(1-lag)+N(0,.012); no forest-type effect; 2.5% missing EVI. No Chinese coordinate/forest map is invented.'
    def do_acquire(self):
        sources=acquisition.blockers(); self.table('source_manifest.csv',sources)
        if self.mode=='real': self.manifest['public_partial_data']=acquisition.partial_modis_quality(self.folder/'data')
    def do_prepare(self):
        if self.mode=='synthetic':
            data_key=digest({'seed':self.cfg['run']['seed'],'grids':self.cfg['data']['synthetic_grids'],'data_module':digest(ROOT/'src/ecofm/data.py')})[:16]
            cache=ROOT/'data/synthetic'/data_key; cache.mkdir(parents=True,exist_ok=True)
            names=['samples','hydro_daily','hydro_pentad','eco_series']
            if all((cache/f'{n}.parquet').exists() for n in names):
                frames=[pd.read_parquet(cache/f'{n}.parquet') for n in names]
            else:
                frames=list(data.synthetic(self.cfg))
                for n,df in zip(names,frames):
                    df['data_mode']='synthetic'; df.to_parquet(cache/f'{n}.parquet',index=False)
        else: frames=list(data.read_real_inputs(self.cfg)); names=['samples','hydro_daily','hydro_pentad','eco_series']
        samples,daily,pent,series=frames
        for df,key in [(samples,['sample_id']),(daily,['grid_id','date']),(pent,['grid_id','pentad_id']),(series,['sample_id','slot_id'])]: data.validate_table(df,key,self.mode)
        self.manifest['data_counts']={'grids':samples.grid_id.nunique(),'forest_samples':len(samples),'daily_rows':len(daily),'eco_slots':len(series),'first_date':str(daily.date.min()),'last_date':str(daily.date.max())}
        for n,df in zip(names,frames): self.table(n+'.parquet',df)
        self.save('prepared',frames)
        qual=series.merge(samples[['sample_id','forest_type','block_id']],on='sample_id').groupby(['year','forest_type','block_id']).agg(slots=('evi','size'),valid=('evi_valid','sum'),mean_qa_fraction=('qa_fraction','mean')).reset_index()
        qual['valid_fraction']=qual.valid/qual.slots; self.table('quality_report.csv',qual)
    def do_events(self):
        samples,daily,pent,series=self.load('prepared')
        ev=ecology.drought_events(pent,minimum=self.cfg['ecology']['minimum_pentads'],rate_threshold=self.cfg['ecology']['flash_rate_pp_per_pentad'],rate_definition=self.cfg['ecology']['rate_definition'])
        ev=windows.assign_event_groups(ev,samples)
        self.table('drought_events.parquet',ev); self.save('events',ev)
        # Research-period MPDD only; reference-period event diagnostics remain separate.
        self.table('monthly_mpdd.parquet',ecology.monthly_mpdd(ev,daily.loc[daily.date>='2001-01-01']))
        self.manifest['event_counts']={str(k):int(v) for k,v in ev.loc[ev.start>='2001-01-01'].groupby(['fd_sd','censored']).size().to_dict().items()}
    def do_split(self):
        samples,_,_,series=self.load('prepared'); events=self.load('events')
        X,Y,manifest,eco,bases,excluded=windows.build_windows(samples,series,events,self.cfg)
        if not X: raise ValueError('No eligible windows')
        audit=windows.audit_splits(manifest)
        self.table('windows.parquet',manifest); self.table('split_manifest.parquet',manifest)
        self.table('eco_events.parquet',eco); self.table('baselines.parquet',bases)
        self.save('windows',(X,Y,manifest,eco)); self.manifest['window_exclusions']=excluded
        spatial,sreport=windows.spatial_assignment(samples,self.cfg['run']['seed'],self.cfg['split']['spatial_buffer_km'],self.cfg['split']['minimum_blocks'])
        self.manifest['spatial_protocol']=sreport
        self.manifest['split_counts']=manifest.loc[manifest.reason=='selected'].groupby('split').size().to_dict()
        # Mutate all future vegetation, QA and post-outcome columns for a fixed window list.
        probes=X[:3]+[x for x in X if x.meta['split']=='test'][:3]; unchanged=[]
        for x in probes:
            s=series.loc[series.sample_id==x.sample_id].sort_values('slot_start').reset_index(drop=True).copy()
            s.loc[s.slot_start>=x.origin,['evi','ndvi']]=9999
            s.loc[s.slot_start>=x.origin,['evi_valid','ndvi_valid']]=False
            s.loc[s.slot_start>=x.origin,'qa_fraction']=0
            s['recovery_label']='intentionally_permuted_future_label'
            sample=next(samples.loc[samples.sample_id==x.sample_id].itertuples(index=False))
            i=int(np.flatnonzero(s.slot_start==x.origin)[0]); e=events.loc[events.grid_id==x.meta['grid_id']]
            z=windows.make_input(s,sample,i,len(x.past_target),len(x.baseline),e,self.cfg); z.meta.update(split=x.meta['split'],fold=x.meta['fold'])
            if 'heldout_blocks' in x.meta: z.meta['heldout_blocks']=x.meta['heldout_blocks']
            if windows.input_hash(x)!=windows.input_hash(z): raise AssertionError('Future outcome perturbation changed model input')
            unchanged.append(x.window_id)
        audit.update(future_mutation_windows=unchanged,future_mutation_fields=['EVI','NDVI','QA','response_label'],status='PASS')
        self.manifest['leakage_audit']=audit
        (self.folder/'reports/leakage_audit.md').write_text('# Leakage audit\n\n```json\n'+json.dumps(audit,indent=2)+'\n```\n\nEvaluation is gated on this audit. Fixed window eligibility is not recomputed in the target-mutation test.\n')
    def partitions(self):
        X,Y,_,_=self.load('windows')
        return {s:([x for x in X if x.meta['split']==s],[y for x,y in zip(X,Y) if x.meta['split']==s]) for s in ['train','val','test']}
    def do_fit(self):
        if self.manifest.get('leakage_audit',{}).get('status')!='PASS': raise AssertionError('No passing leakage audit; refuse performance reporting')
        parts=self.partitions(); train,ty=parts['train']; val,vy=parts['val']; test,tey=parts['test']
        if not train or not val or not test: raise Blocked('One or more train/val/test partitions empty')
        fitted={}; predictions={}; statuses=[]; aux={}
        for method in [models.Seasonal(),models.XGBoost(self.cfg),models.BiGRU(self.cfg),models.Moirai(self.cfg,self.folder/'checkpoints/moirai')]:
            start=time.perf_counter(); folder=self.folder/'checkpoints'/method.name; folder.mkdir(exist_ok=True)
            try:
                if isinstance(method,models.Moirai):
                    # Actual checkpoint smoke with missing data is run before benchmark inference.
                    smoke=copy.deepcopy(val[:2]); smoke[0].past_target[0,0]=np.nan; smoke[0].past_target_mask[0,0]=False
                    got=method.predict(smoke)
                    if got.shape!=(len(smoke),12): raise AssertionError('Moirai checkpoint smoke shape')
                    shutil.copy(method.folder/'moirai_result.json',self.folder/'reports/moirai_checkpoint_smoke.json')
                else: method.fit(train,ty,val,vy,folder)
                for split in ['val','test']:
                    xx=parts[split][0]
                    predictions[(method.name,split)]=method.predict(xx)
                    if isinstance(method,models.Moirai):
                        aux[(method.name,split)]=copy.deepcopy(method.last_aux)
                        shutil.copy(method.folder/'moirai_result.json',self.folder/f'reports/moirai_{split}_evidence.json')
                        shutil.copy(method.folder/'moirai_result.npz',self.folder/f'predictions/moirai_{split}_samples.npz')
                statuses.append({'model':method.name,'status':'SYNTHETIC_SMOKE' if self.mode=='synthetic' else 'PASS','elapsed_seconds':time.perf_counter()-start,'params':getattr(method,'params',np.nan)})
                fitted[method.name]=method
            except Exception as e:
                self.log.exception('MODEL %s FAILED',method.name)
                status='BLOCKED' if isinstance(e,Blocked) else 'FAILED'
                statuses.append({'model':method.name,'status':status,'reason':str(e),'elapsed_seconds':time.perf_counter()-start})
                (folder/'failed.log').write_text(traceback.format_exc())
        self.table('model_execution.csv',pd.DataFrame(statuses),'tables'); self.manifest['model_statuses']=statuses
        # Evidence: persisted weights, fixed training IDs, actual scaler state.
        self.manifest['training_window_ids']=[x.window_id for x in train]
        self.manifest['checkpoint_hashes']={str(p.relative_to(self.folder)):digest(p) for p in (self.folder/'checkpoints').rglob('*') if p.is_file() and p.suffix in ['.pt','.json','.pkl']}
        self.save('fitted',fitted); self.save('predictions',predictions); self.save('probabilistic',aux)
    def do_retrieve(self):
        parts=self.partitions(); predictions=self.load('predictions'); train,ty=parts['train']
        rag=retrieval.EcoRAG(self.cfg).fit(train,ty); base='A3_Moirai' if ('A3_Moirai','test') in predictions else 'A2_BiGRU'
        if (base,'test') not in predictions: raise Blocked('Neither Moirai nor BiGRU baseline available')
        records=[]; supports={}
        val,vy=parts['val']; val_y=np.stack([y.future_evi[:,0] for y in vy]); val_m=np.stack([y.future_mask[:,0] for y in vy]); val_b=np.stack([x.baseline for x in val])
        event=np.array([bool(x.meta['event_id']) for x in val])[:,None]
        eligible=val_m&np.isfinite(val_b)&(val_b>.1)&event
        chosen={}
        for mode,tag in [('random','B2_Random'),('sequence','B3_Sequence'),('full','B4_Full'),('minus_history','B5_NoHistory'),('minus_drought','B6_NoDrought')]:
            scores=[]
            # Rank and donor sets do not depend on lambda; one retrieval per variant.
            fullpred,support=rag.predict(val,predictions[(base,'val')],1,mode)
            for lam in self.cfg['retrieval']['lambda_candidates']:
                pred=(1-lam)*predictions[(base,'val')]+lam*fullpred
                ratio_error=np.divide(abs(val_y-pred),val_b,out=np.full_like(val_y,np.nan),where=eligible)
                score=float(np.nanmean(ratio_error)) if np.isfinite(ratio_error).any() else np.inf
                scores.append((score,lam))
                records.append({'experiment':tag,'mode':mode,'split':'val','lambda':lam,'selection_anomaly_mae':score,'support_fraction':float(support.mean()),'base_model':base})
            selected=min(scores,key=lambda x:(x[0],x[1]))[1]; chosen[mode]=selected
            for split in ['val','test']:
                xx=parts[split][0]; out,sup=rag.predict(xx,predictions[(base,split)],selected,mode)
                predictions[(tag,split)]=out; supports[(tag,split)]=sup
        for split in ['val','test']:
            xx=parts[split][0]; seasonal=np.stack([x.baseline for x in xx])
            out,sup=rag.predict(xx,seasonal,1,'full'); predictions[('A5_EcoRAG_only',split)]=out; supports[('A5_EcoRAG_only',split)]=sup
            label='A6_Moirai_EcoRAG' if base=='A3_Moirai' else 'A7_BiGRU_EcoRAG'
            predictions[(label,split)]=predictions[('B4_Full',split)]
            supports[(label,split)]=supports[('B4_Full',split)]
        self.table('validation_selection.csv',pd.DataFrame(records),'tables')
        self.table('retrieval_audit.parquet',pd.DataFrame(rag.audit),'retrieval')
        self.manifest['retrieval']={**retrieval.donor_audit(rag),'base_model':base,'selected_lambda':chosen,'train_ids':rag.train_ids,'distance_scalers':{k:[a.tolist() for a in v] for k,v in rag.scale.items()}}
        self.save('rag',rag); self.save('supports',supports); self.save('predictions',predictions)
    def do_scenario(self):
        parts=self.partitions(); train=parts['train'][0]; test,targets=parts['test']; fitted=self.load('fitted')
        pool=[x for x in train if x.meta['event_id'] and not x.meta.get('event_censored',False)]
        anchors=[x for x in test if x.meta['event_id']][:self.cfg['scenarios']['max_anchors']]
        support=scenarios.ScenarioSupport().fit(train)
        thresholds=scenarios.state_thresholds(pool,self.cfg)
        manifests=[]; trajectories=[]; results=[]
        candidates=[]; labels=[]; fixed_four={}
        for a in anchors:
            candidates.append(scenarios.construct(a)); labels.append((a,'CF0','',{}))
            for contrast in ['CF1','CF2']:
                desired=None if contrast=='CF1' else ('Normal' if scenarios.state_of(a,thresholds)=='High' else 'High')
                matches,rejects=scenarios.match_for_science(a,pool,contrast,self.cfg,thresholds,desired)
                found=False; reason='no_matching_donor'; details={}
                for dist,d in matches:
                    try: x=scenarios.construct(a,history=d if contrast=='CF2' else None,climate=d if contrast=='CF1' else None)
                    except ValueError as e: reason=str(e); continue
                    ok,reason,details=support.validate(x,a)
                    if ok:
                        candidates.append(x); labels.append((a,contrast,'',{'match_distance':dist,**details})); found=True; break
                if not found:
                    manifests.append({'anchor_window_id':a.window_id,'contrast_id':contrast,'scenario_status':'UNSUPPORTED','reject_reason':reason,'rejection_counts':json.dumps(rejects),'support_scores':json.dumps(clean(details))})
            pools={}
            for label,contrast,desired in [('F','CF1','FD'),('S','CF1','SD'),('H','CF2','High'),('N','CF2','Normal')]:
                found,_=scenarios.match_for_science(a,pool,contrast,self.cfg,thresholds,desired)
                pools[label]=[d for _,d in found[:2]]
            valid=None; reject='four_donor_cells_missing'
            if all(pools.values()):
                import itertools
                for fast,slow,high,normal in itertools.product(pools['F'],pools['S'],pools['H'],pools['N']):
                    four,reject=scenarios.four_way(a,fast,slow,high,normal,support)
                    if four: valid=four; break
            if valid:
                for label,x in valid.items(): candidates.append(x); labels.append((a,'CF4',label,{}))
            else: manifests.append({'anchor_window_id':a.window_id,'contrast_id':'CF4','scenario_status':'UNSUPPORTED','reject_reason':reject})
        if not candidates: raise Blocked('No event anchors for scenario execution')
        rag=self.load('rag'); model_names=[n for n in ['A2_BiGRU','A3_Moirai'] if n in fitted]
        for name in model_names:
            model=fitted[name]; pred=model.predict(candidates)
            factual_idx=[i for i,label in enumerate(labels) if label[1]=='CF0']
            # Same complete batch and RNG order: truly no-replacement identity test.
            repeat=model.predict(candidates)
            if not np.array_equal(pred[factual_idx],repeat[factual_idx]): raise AssertionError(f'{name} CF0 nonidentity under same seed/order')
            factual={labels[i][0].window_id:pred[i] for i in factual_idx}
            for i,(x,(a,contrast,cell,info)) in enumerate(zip(candidates,labels)):
                sid=f'{name}_{a.window_id}_{contrast}_{cell}'
                row={'scenario_id':sid,'anchor_window_id':a.window_id,'contrast_id':contrast,'cell':cell,'model_id':name,'scenario_status':'SYNTHETIC_SMOKE' if self.mode=='synthetic' else 'PASS','history_donor_id':x.meta.get('history_donor_id',''),'climate_donor_id':x.meta.get('climate_donor_id',''),'baseline_id':a.meta['baseline_id'],'reject_reason':'','allowed_changes':json.dumps(x.meta.get('allowed_changes',[])),'support_scores':json.dumps(clean(info)),'matching_covariates':'same_grid, same_season, same_type, same_climate; minimum±5pp, duration±10days; history±0.10 for CF1','retrieval_ids':'[]'}
                manifests.append(row)
                kwargs=dict(baseline=a.baseline,starts=a.dates[-12:],ends=a.meta['ends'],event_start=a.meta['event_start'],water_end=a.meta['water_end'],growing=a.meta['growing'])
                cf=ecology.response_metrics(pred[i],**{**kwargs,'event_start':x.meta['event_start'],'water_end':x.meta['water_end']}); fa=ecology.response_metrics(factual[a.window_id],**kwargs)
                results.append({'scenario_id':sid,'contrast':contrast,'cell':cell,'model':name,'anchor_window_id':a.window_id,'status':row['scenario_status'],'loss_cum':cf['loss_cum'],'delta_loss_cum':cf['loss_cum']-fa['loss_cum'],'delta_loss_max':cf['loss_max']-fa['loss_max'],'delta_evi_mean':float((pred[i]-factual[a.window_id]).mean()),'recovery_status':cf['censor_flag'],'interval_status':'NOT_ESTIMATED_model_difference_only'})
                if contrast=='CF4': fixed_four.setdefault((name,a.window_id),{})[cell]=cf['loss_cum']
                for h in range(12): trajectories.append({'scenario_id':sid,'anchor_window_id':a.window_id,'model':name,'contrast':contrast,'cell':cell,'horizon':h+1,'date':a.dates[-12+h],'factual_pred':factual[a.window_id][h],'scenario_pred':pred[i,h],'delta_trajectory':pred[i,h]-factual[a.window_id][h]})
                if name=='A3_Moirai' and contrast!='CF0':
                    lam=self.manifest['retrieval']['selected_lambda']['full']
                    donors,w,_=rag.retrieve_for_prediction(a)
                    # Frozen donors retained only if still satisfy scenario support/calipers.
                    eligible=[j for j,d in enumerate(donors) if max(rag.distance(x,d.input).values())<=self.cfg['retrieval']['group_caliper'] and rag.combine(rag.distance(x,d.input))<=rag.threshold]
                    frozen=[donors[j] for j in eligible]; fw=np.array([w[j] for j in eligible]); fw=fw/fw.sum() if fw.sum() else fw
                    fixed,_=retrieval.fuse(a.baseline,pred[i],frozen,fw,lam,self.cfg['retrieval']['min_donors'])
                    changed,_=rag.predict([x],pred[i:i+1],lam)
                    # Exclude construction donor from retrieval to avoid replay sensitivity.
                    excluded={x.meta.get('history_donor_id'),x.meta.get('climate_donor_id')}
                    kept=[j for j,d in enumerate(donors) if d.input.window_id not in excluded]
                    ew=w[kept]; ew=ew/ew.sum() if ew.sum() else ew
                    no_replay,_=retrieval.fuse(a.baseline,pred[i],[donors[j] for j in kept],ew,lam,self.cfg['retrieval']['min_donors'])
                    for sensitivity,pp in [('frozen_retrieval',fixed),('scenario_retrieval',changed[0]),('exclude_scenario_donor',no_replay)]:
                        results.append({'scenario_id':sid,'contrast':contrast,'model':'A6_'+sensitivity,'anchor_window_id':a.window_id,'status':row['scenario_status'],'delta_evi_vs_pure_fm':float((pp-pred[i]).mean()),'interval_status':'NOT_ESTIMATED'})
        for (name,a),values in fixed_four.items(): results.append({'contrast':'CF4_interaction','model':name,'anchor_window_id':a,'delta_loss_cum':scenarios.interaction(values),'status':'SYNTHETIC_SMOKE' if self.mode=='synthetic' else 'PASS'})
        for r in manifests:
            if r['scenario_status']=='UNSUPPORTED': results.append({'contrast':r['contrast_id'],'anchor_window_id':r['anchor_window_id'],'status':'UNSUPPORTED','reason':r['reject_reason']})
        for optional in ['CF3','CF5']: results.append({'contrast':optional,'status':'NOT_RUN','reason':'P1 deferred until genuine real P0 support'})
        self.table('scenario_manifest.parquet',pd.DataFrame(manifests),'scenarios')
        self.table('scenario_trajectories.parquet',pd.DataFrame(trajectories),'scenarios')
        self.table('counterfactual_results.csv',pd.DataFrame(results),'tables')
        self.manifest['scenarios']={'anchors':len(anchors),'supported_model_scenarios':sum(r.get('scenario_status')!='UNSUPPORTED' for r in manifests),'unsupported':sum(r.get('scenario_status')=='UNSUPPORTED' for r in manifests),'CF0_identity':'PASS','joint_support_limit':support.limit,'causal_identification':False}
    def do_evaluate(self):
        if self.manifest.get('leakage_audit',{}).get('status')!='PASS': raise AssertionError('Leakage gate failed')
        parts=self.partitions(); predictions=self.load('predictions'); aux=self.load('probabilistic'); supports=self.load('supports')
        train_events=[x.meta['min_percentile'] for x in parts['train'][0] if x.meta['event_id']]
        extreme=float(np.quantile(train_events,.1)) if train_events else None
        self.manifest['extreme_threshold_train_only']=extreme
        tables=[]; points=[]; per={}
        common_masks={split:np.logical_and.reduce([np.isfinite(p) for (name,s),p in predictions.items() if s==split and name in ['A0_Seasonal','A1_XGBoost','A2_BiGRU','A3_Moirai']]) for split in ['val','test']}
        for (name,split),pred in predictions.items():
            xx,yy=parts[split]
            table,pm=evaluation.evaluate_predictions(xx,yy,pred,name,self.cfg,extreme,aux.get((name,split)))
            cy=copy.deepcopy(yy)
            for i,y in enumerate(cy): y.future_mask[:,0] &= common_masks[split][i]
            common_table,_=evaluation.evaluate_predictions(xx,cy,pred,name,self.cfg,extreme)
            common_table=common_table.loc[common_table.stratum=='all'].copy(); common_table['stratum']='common_base_model_coverage'
            table=pd.concat([table,common_table],ignore_index=True)
            if (name,split) in supports:
                sup=supports[(name,split)]; table['supported_slot_fraction']=float(sup.mean()); table['supported_window_fraction']=float(sup.any(axis=1).mean())
            tables.append(table); per[(name,split)]=pm
            for i,(x,y) in enumerate(zip(xx,yy)):
                for h in range(12):
                    r={'window_id':x.window_id,'sample_id':x.sample_id,'model':name,'fold':x.meta['fold'],'split':split,'seed':self.cfg['run']['seed'],'horizon':h+1,'date':x.dates[-12+h],'observed':y.future_evi[h,0],'prediction':pred[i,h],'target_valid':bool(y.future_mask[h,0]),'baseline':x.baseline[h]}
                    if (name,split) in aux: r.update(q10=aux[(name,split)]['q10'][i,h],q90=aux[(name,split)]['q90'][i,h])
                    points.append(r)
        metrics=pd.concat(tables,ignore_index=True)
        for name in ['A0_Seasonal','A1_XGBoost','A2_BiGRU','A3_Moirai','A4_Moirai_adapted','A5_EcoRAG_only','A6_Moirai_EcoRAG','A7_BiGRU_EcoRAG','A8_Chronos2']:
            if name not in metrics.model.values:
                record=next((r for r in self.manifest['model_statuses'] if r['model']==name),{'model':name,'status':'NOT_RUN','reason':'P1 deferred or main pretrained model unavailable'})
                metrics=pd.concat([metrics,pd.DataFrame([record])],ignore_index=True)
        self.table('predictions.parquet',pd.DataFrame(points),'predictions'); self.table('model_metrics.csv',metrics,'tables')
        ablations=[]; base=self.manifest['retrieval']['base_model']
        for tag,name in [('B0',base),('B1','A5_EcoRAG_only'),('B2','B2_Random'),('B3','B3_Sequence'),('B4','B4_Full'),('B5','B5_NoHistory'),('B6','B6_NoDrought')]:
            for split in ['val','test']:
                pp=per[(name,split)]; b=per[(base,split)]
                ablations.append({'experiment':tag,'model':name,'base_model':base,'split':split,'scope':'all_events','status':'SYNTHETIC_SMOKE' if self.mode=='synthetic' else 'PASS',**evaluation.paired_improvement(b,pp,self.cfg)})
                common=np.logical_and.reduce([supports[(n,split)].any(axis=1) for n in ['B2_Random','B3_Sequence','B4_Full','B5_NoHistory','B6_NoDrought']])
                ablations.append({'experiment':tag,'model':name,'base_model':base,'split':split,'scope':'common_supported','status':'SYNTHETIC_SMOKE' if common.any() and self.mode=='synthetic' else 'PASS' if common.any() else 'INSUFFICIENT_SUPPORT',**evaluation.paired_improvement(b.loc[common],pp.loc[common],self.cfg)})
        for tag in ['B7','B8']: ablations.append({'experiment':tag,'status':'NOT_RUN','reason':'P1 extra distance/caliper/K search deferred; P0 lambda validation performed'})
        self.table('ablation_metrics.csv',pd.DataFrame(ablations),'tables')
        _,_,_,eco=self.load('windows')
        science=analysis.observational_results(eco,self.cfg)
        hydro=self.load('events'); hydro=hydro.loc[hydro.start>='2001-01-01']
        daily=self.load('prepared')[1]; daily=daily.loc[daily.date>='2001-01-01'].copy(); daily['year']=daily.date.dt.year
        observable_years=daily.sm_0_100.notna().groupby([daily.grid_id,daily.year]).mean().sum()
        for kind,g in hydro.groupby('fd_sd'):
            science=pd.concat([science,pd.DataFrame([{'analysis':'C1','fd_sd':kind,'status':'SYNTHETIC_SMOKE' if self.mode=='synthetic' else 'PASS','n':len(g),'unique_hydro_events':g.hydro_event_id.nunique(),'observable_grid_year_equivalents':observable_years,'frequency_per5_observable_gridyears':len(g)/observable_years*5,'mean_duration_days':g.duration_days.mean(),'censored_fraction':g.censored.mean(),'note':'PF/NF share exposure; events counted once per grid'}])],ignore_index=True)
        self.table('science_results.csv',science,'tables')
        self.table('per_window_metrics.parquet',pd.concat(per.values(),ignore_index=True),'tables')
        self.robustness(parts)
        self.history_length_experiment(parts)
        self.manifest['scientific_claims_permitted']=False # Separate real data/support assessment required.
    def history_length_experiment(self,parts):
        samples,_,_,series=self.load('prepared'); events=self.load('events')
        rows=[]; prediction_rows=[]
        for length in [23,69]:
            cfg=copy.deepcopy(self.cfg); cfg['model']['context_length']=length
            alternate={}
            for split,(xx,yy) in parts.items():
                converted=[]
                for old in xx:
                    s=series.loc[series.sample_id==old.sample_id].sort_values('slot_start').reset_index(drop=True)
                    i=int(np.flatnonzero(s.slot_start==old.origin)[0])
                    sample=next(samples.loc[samples.sample_id==old.sample_id].itertuples(index=False))
                    x=windows.make_input(s,sample,i,length,12,events.loc[events.grid_id==old.meta['grid_id']],cfg)
                    x.window_id=old.window_id; x.meta.update(split=split,fold=old.meta['fold'])
                    if 'heldout_blocks' in old.meta: x.meta['heldout_blocks']=old.meta['heldout_blocks']
                    converted.append(x)
                alternate[split]=(converted,yy)
            for method in [models.XGBoost(cfg),models.Moirai(cfg,self.folder/f'checkpoints/history_L{length}_moirai')]:
                label=f'L{length}_{method.name}'; folder=self.folder/'checkpoints'/label; folder.mkdir(exist_ok=True)
                start=time.perf_counter()
                try:
                    if not isinstance(method,models.Moirai): method.fit(*alternate['train'],*alternate['val'],folder)
                    for split in ['val','test']:
                        xx,yy=alternate[split]; pred=method.predict(xx)
                        metric,per=evaluation.evaluate_predictions(xx,yy,pred,label,cfg)
                        metric['context_length']=length; metric['elapsed_seconds']=time.perf_counter()-start
                        rows.extend(metric.to_dict('records'))
                        for i,x in enumerate(xx):
                            for h in range(12): prediction_rows.append({'window_id':x.window_id,'model':label,'split':split,'context_length':length,'horizon':h+1,'prediction':pred[i,h],'observed':yy[i].future_evi[h,0],'target_valid':bool(yy[i].future_mask[h,0])})
                except Exception as e:
                    self.log.exception('History experiment %s failed',label)
                    (folder/'failed.log').write_text(traceback.format_exc())
                    rows.append({'model':label,'context_length':length,'status':'FAILED','reason':str(e)})
        original=pd.read_csv(self.folder/'tables/model_metrics.csv')
        original=original.loc[original.model.isin(['A1_XGBoost','A3_Moirai'])].copy(); original['context_length']=46
        results=pd.concat([original,pd.DataFrame(rows)],ignore_index=True)
        self.table('history_length_metrics.csv',results,'tables'); self.table('history_predictions.parquet',pd.DataFrame(prediction_rows),'predictions')
        ablations=pd.read_csv(self.folder/'tables/ablation_metrics.csv')
        results['experiment']='E06_history_length'; results['scope']='same_69_slot_eligible_window_manifest'
        self.table('ablation_metrics.csv',pd.concat([ablations,results],ignore_index=True),'tables')
    def robustness(self,parts):
        rows=[]; xx,yy=parts['test']
        for threshold in [.85,.90,.95]:
            for x,y in zip(xx,yy):
                if not x.meta['event_id']: continue
                m=ecology.response_metrics(y.future_evi[:,0],x.baseline,x.dates[-12:],x.meta['ends'],x.meta['event_start'],x.meta['water_end'],mask=y.future_mask[:,0],growing=x.meta['growing'],recovery_ratio=threshold)
                rows.append({'sensitivity':'recovery_ratio','parameter':threshold,'window_id':x.window_id,'status':'SYNTHETIC_SMOKE' if self.mode=='synthetic' else 'PASS','censor_flag':m['censor_flag'],'recovery_gap_lower':m['recovery_gap_lower'],'loss_cum':m['loss_cum']})
        _,_,pent,_=self.load('prepared')
        # Regenerate events for changed definition; never reuse labels as if unchanged.
        for definition in ['threshold40','last_above40']:
            events=ecology.drought_events(pent,rate_definition=definition)
            for kind,g in events.loc[events.start>='2001-01-01'].groupby('fd_sd'):
                rows.append({'sensitivity':'drought_rate_definition','definition':definition,'fd_sd':kind,'n_events':len(g),'status':'SYNTHETIC_SMOKE' if self.mode=='synthetic' else 'PASS','scope':'descriptive_event_recomputation_only; affected models not refitted'})
        self.table('robustness.csv',pd.DataFrame(rows),'tables')
    def do_report(self):
        from .reporting import generate_report
        generate_report(self)
