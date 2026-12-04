"""Shared target-free interfaces, masked supervision and frozen zero-shot adapter."""
from pathlib import Path
import pickle,subprocess,time,json,os
import numpy as np
import torch
from torch import nn
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor
from .config import ROOT,Blocked,digest

def flat(x):
    fields=[x.past_target,x.past_target_mask,x.past_only_cov,x.past_only_mask,x.known_cov,x.known_cov_mask,x.static_cov,x.static_mask]
    return np.concatenate([np.nan_to_num(a,nan=0).ravel() for a in fields]).astype('float32')

def recurrent(x):
    L=len(x.past_target)
    hist=np.concatenate([x.past_target,x.past_target_mask,x.past_only_cov,x.past_only_mask,x.known_cov[:L],x.known_cov_mask[:L]],axis=1)
    future=np.concatenate([x.known_cov[L:],x.known_cov_mask[L:]],axis=1)
    static=np.concatenate([x.static_cov,x.static_mask])
    return tuple(np.nan_to_num(a,nan=0).astype('float32') for a in (hist,future,static))

class Seasonal:
    name='A0_Seasonal'
    def fit(self,*args,**kwargs): return self
    def predict(self,inputs): return np.stack([x.baseline for x in inputs])

class XGBoost:
    name='A1_XGBoost'
    def __init__(self,cfg): self.cfg=cfg; self.models=[]
    def fit(self,train,targets,val,vtargets,folder):
        X=np.stack([flat(x) for x in train]); V=np.stack([flat(x) for x in val])
        Y=np.stack([y.future_evi[:,0] for y in targets]); M=np.stack([y.future_mask[:,0] for y in targets])&np.isfinite(Y)
        VY=np.stack([y.future_evi[:,0] for y in vtargets]); VM=np.stack([y.future_mask[:,0] for y in vtargets])&np.isfinite(VY)
        # Trees use raw physical values and explicit masks; no global scaling.
        for h in range(Y.shape[1]):
            model=XGBRegressor(n_estimators=self.cfg['model']['xgb_trees'],max_depth=4,learning_rate=.05,n_jobs=4,random_state=self.cfg['run']['seed'],objective='reg:squarederror',tree_method='hist',early_stopping_rounds=8)
            if not M[:,h].any() or not VM[:,h].any(): raise ValueError('No valid XGB target at horizon')
            model.fit(X[M[:,h]],Y[M[:,h],h],eval_set=[(V[VM[:,h]],VY[VM[:,h],h])],verbose=False)
            model.save_model(Path(folder)/f'xgb_h{h:02d}.json'); self.models.append(model)
        return self
    def predict(self,inputs):
        X=np.stack([flat(x) for x in inputs])
        return np.column_stack([m.predict(X) for m in self.models])

class GRUNet(nn.Module):
    def __init__(self,hist_dim,future_dim,static_dim,H,hidden=64,layers=2):
        super().__init__()
        self.history=nn.GRU(hist_dim,hidden,layers,batch_first=True,bidirectional=True,dropout=.1)
        self.scenario=nn.GRU(future_dim,hidden,layers,batch_first=True,bidirectional=True,dropout=.1)
        self.head=nn.Sequential(nn.Linear(4*hidden+static_dim,128),nn.ReLU(),nn.Linear(128,H))
    def forward(self,h,f,s):
        _,hh=self.history(h); _,ff=self.scenario(f)
        return self.head(torch.cat([hh[-2],hh[-1],ff[-2],ff[-1],s],dim=1))

class BiGRU:
    name='A2_BiGRU'
    def __init__(self,cfg):
        self.cfg=cfg; self.scalers=[StandardScaler() for _ in range(3)]
        self.device='cuda' if cfg['run']['device']!='cpu' and torch.cuda.is_available() else 'cpu'
    def arrays(self,inputs,fit=False):
        a=[np.stack(v) for v in zip(*(recurrent(x) for x in inputs))]
        out=[]
        for values,scaler in zip(a,self.scalers):
            shape=values.shape; z=values.reshape(-1,shape[-1])
            z=scaler.fit_transform(z) if fit else scaler.transform(z)
            out.append(torch.tensor(z.reshape(shape),dtype=torch.float32,device=self.device))
        return out
    def fit(self,train,targets,val,vtargets,folder):
        torch.manual_seed(self.cfg['run']['seed']); torch.set_num_threads(4)
        if self.device=='cuda': torch.cuda.manual_seed_all(self.cfg['run']['seed'])
        torch.backends.cudnn.deterministic=True; torch.backends.cudnn.benchmark=False
        a=self.arrays(train,True); va=self.arrays(val)
        Y=torch.tensor(np.stack([np.nan_to_num(y.future_evi[:,0]) for y in targets]),device=self.device,dtype=torch.float32)
        M=torch.tensor(np.stack([y.future_mask[:,0]&np.isfinite(y.future_evi[:,0]) for y in targets]),device=self.device)
        VY=torch.tensor(np.stack([np.nan_to_num(y.future_evi[:,0]) for y in vtargets]),device=self.device,dtype=torch.float32)
        VM=torch.tensor(np.stack([y.future_mask[:,0]&np.isfinite(y.future_evi[:,0]) for y in vtargets]),device=self.device)
        self.net=GRUNet(a[0].shape[-1],a[1].shape[-1],a[2].shape[-1],Y.shape[-1],self.cfg['model']['bigru_hidden'],self.cfg['model']['bigru_layers']).to(self.device)
        optim=torch.optim.AdamW(self.net.parameters(),lr=1e-3)
        best=float('inf'); wait=0; history=[]; best_state=None
        for epoch in range(self.cfg['model']['bigru_max_epochs']):
            self.net.train(); losses=[]
            perm=torch.randperm(len(train),device=self.device)
            for idx in perm.split(self.cfg['model']['batch_size']):
                optim.zero_grad(); pred=self.net(*(x[idx] for x in a))
                loss=nn.functional.smooth_l1_loss(pred[M[idx]],Y[idx][M[idx]])
                if not torch.isfinite(loss): raise ValueError('Non-finite training loss')
                loss.backward(); nn.utils.clip_grad_norm_(self.net.parameters(),1.0); optim.step(); losses.append(float(loss.detach()))
            self.net.eval()
            with torch.no_grad(): mae=float((self.net(*va)[VM]-VY[VM]).abs().mean())
            history.append({'epoch':epoch+1,'train_huber':float(np.mean(losses)),'val_mae':mae})
            if mae<best:
                best=mae; wait=0; best_state={k:v.detach().cpu().clone() for k,v in self.net.state_dict().items()}
            else: wait+=1
            if wait>=self.cfg['model']['early_stop_patience']: break
        self.net.load_state_dict(best_state); self.net.eval()
        torch.save({'state_dict':best_state,'config':self.cfg,'train_window_ids':[x.window_id for x in train]},Path(folder)/'bigru.pt')
        with open(Path(folder)/'bigru_scalers.pkl','wb') as f: pickle.dump(self.scalers,f)
        Path(folder,'bigru_training.json').write_text(json.dumps(history,indent=2))
        self.params=sum(p.numel() for p in self.net.parameters())
        return self
    def predict(self,inputs):
        self.net.eval()
        with torch.no_grad(): return self.net(*self.arrays(inputs)).cpu().numpy()

class Moirai:
    name='A3_Moirai'
    def __init__(self,cfg,folder): self.cfg=cfg; self.folder=Path(folder); self.last_aux=None
    def predict(self,inputs):
        interpreter=ROOT/'.venv_moirai/bin/python'
        checkpoint=ROOT/'weights/moirai-1.1-R-small'
        if not interpreter.exists() or not (checkpoint/'model.safetensors').exists():
            raise Blocked('Real Moirai interpreter/checkpoint absent')
        request=self.folder/'moirai_request.npz'; result=self.folder/'moirai_result.npz'
        self.folder.mkdir(parents=True,exist_ok=True)
        def cov(x):
            static=np.repeat(x.static_cov[None,:],len(x.known_cov),axis=0)
            return np.concatenate([x.known_cov,static],axis=1)
        # No target object is serialized. Static constant channels are physical values.
        np.savez(request,past=np.stack([np.where(x.past_target_mask,x.past_target,np.nan)[:,0] for x in inputs]),known=np.stack([cov(x) for x in inputs]),past_only=np.stack([np.where(x.past_only_mask,x.past_only_cov,np.nan) for x in inputs]))
        cmd=[str(interpreter),str(ROOT/'scripts/moirai_worker.py'),'--input',str(request),'--output',str(result),'--checkpoint',str(checkpoint),'--samples',str(self.cfg['model']['moirai_num_samples']),'--seed',str(self.cfg['run']['seed'])]
        proc=subprocess.run(cmd,capture_output=True,text=True,env={**os.environ,'OMP_NUM_THREADS':'4','OPENBLAS_NUM_THREADS':'4'},timeout=1800)
        (self.folder/'moirai_worker.log').write_text(proc.stdout+'\n'+proc.stderr)
        if proc.returncode: raise RuntimeError(f'Moirai actual inference FAILED: {proc.stderr[-1200:]}')
        z=np.load(result); self.last_aux={k:z[k] for k in z.files if k!='point'}
        point=z['point']
        if point.shape!=(len(inputs),self.cfg['model']['prediction_length']) or not np.isfinite(point).all(): raise ValueError('Moirai invalid shape/finite output')
        return point
