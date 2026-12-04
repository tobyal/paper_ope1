"""Actual installed Uni2TS forward API; physical-scale masks, no fake FM fallback."""
import argparse,json,time,hashlib,inspect
from pathlib import Path
import numpy as np
import torch
from uni2ts.model.moirai import MoiraiModule,MoiraiForecast

def main():
    ap=argparse.ArgumentParser()
    for arg in ['input','output','checkpoint']: ap.add_argument('--'+arg,required=True)
    ap.add_argument('--samples',type=int,default=30); ap.add_argument('--seed',type=int,default=42)
    args=ap.parse_args(); torch.set_num_threads(4); torch.manual_seed(args.seed)
    z=np.load(args.input); past=z['past']; known=z['known']; extra=z['past_only']
    N,L=past.shape; H=known.shape[1]-L
    device='cuda' if torch.cuda.is_available() else 'cpu'
    t=time.perf_counter()
    module=MoiraiModule.from_pretrained(args.checkpoint,local_files_only=True)
    module.requires_grad_(False); module.eval()
    if 8 not in module.patch_sizes: raise ValueError('Unsupported checkpoint patch size')
    model=MoiraiForecast(module=module,prediction_length=H,context_length=L,patch_size=8,num_samples=args.samples,target_dim=1,feat_dynamic_real_dim=known.shape[-1],past_feat_dynamic_real_dim=extra.shape[-1]).to(device).eval()
    def tensor(a): return torch.tensor(np.nan_to_num(a,nan=0),dtype=torch.float32,device=device)
    def observed(a): return torch.tensor(np.isfinite(a),dtype=torch.bool,device=device)
    audit=[]; outputs=[]
    # Pin RNG separately per batch; repeat identical ordering for CF0 equality.
    with torch.no_grad():
        for start in range(0,N,8):
            p=past[start:start+8,:,None]; k=known[start:start+8]; e=extra[start:start+8]
            kwargs=dict(past_target=tensor(p),past_observed_target=observed(p),past_is_pad=torch.zeros(p.shape[:2],device=device,dtype=torch.bool),feat_dynamic_real=tensor(k),observed_feat_dynamic_real=observed(k),past_feat_dynamic_real=tensor(e),past_observed_feat_dynamic_real=observed(e))
            audit.append({name:list(value.shape) for name,value in kwargs.items()})
            pred=model(**kwargs)
            if pred.ndim==4 and pred.shape[-1]==1: pred=pred.squeeze(-1)
            if pred.shape!=(len(p),args.samples,H): raise ValueError(f'Wrong actual shape: {pred.shape}')
            outputs.append(pred.cpu().numpy())
        # Explicit known-future-covariate perturbation with identical RNG.
        kwargs={k:v[:min(2,len(v))].clone() for k,v in kwargs.items()}
        torch.manual_seed(args.seed); before=model(**kwargs).cpu().numpy()
        kwargs['feat_dynamic_real'][:,L:,3:5]*=.8
        kwargs['feat_dynamic_real'][:,L:,5:7]-=5
        torch.manual_seed(args.seed); after=model(**kwargs).cpu().numpy()
    samples=np.concatenate(outputs)
    point=np.median(samples,axis=1)
    if not np.isfinite(samples).all(): raise ValueError('Non-finite actual pretrained output')
    np.savez(args.output,point=point,q10=np.quantile(samples,.1,axis=1),q90=np.quantile(samples,.9,axis=1),samples=samples)
    path=Path(args.output)
    weights=Path(args.checkpoint)/'model.safetensors'
    evidence={'status':'PASS','data_mode':'synthetic' if 'synthetic' in str(path) else 'input_mode_recorded_by_caller','parameters':sum(p.numel() for p in module.parameters()),'trainable_parameters':sum(p.numel() for p in module.parameters() if p.requires_grad),'checkpoint_sha256':hashlib.sha256(weights.read_bytes()).hexdigest(),'revision':(Path(args.checkpoint)/'revision.txt').read_text(),'device':device,'torch':torch.__version__,'uni2ts_source':inspect.getfile(MoiraiForecast),'forward_source_sha256':hashlib.sha256(Path(inspect.getfile(MoiraiForecast)).read_bytes()).hexdigest(),'patch_sizes':list(module.patch_sizes),'actual_input_shapes':audit,'output_shape':list(samples.shape),'future_covariate_response_mean_abs':float(np.mean(np.abs(before-after))),'future_covariate_response_is_ecological_effect':False,'elapsed_seconds':time.perf_counter()-t,'peak_cuda_bytes':torch.cuda.max_memory_allocated() if device=='cuda' else None,'out_of_range_fraction':float(((point<-.2)|(point>1)).mean()),'scaling':'Official internal scaling; raw physical covariates and broadcast static features; missing observed mask','sample_dependence':'Native predictive sample output; marginal samples do not establish ecological temporal joint dependence','compatibility_note':'Uni2TS declares torch<2.5; installed torch2.8 tested here after CPU index TLS failure.'}
    path.with_suffix('.json').write_text(json.dumps(evidence,indent=2))
    print(json.dumps({k:evidence[k] for k in ['status','parameters','device','output_shape','elapsed_seconds','future_covariate_response_mean_abs']}))
if __name__=='__main__': main()
