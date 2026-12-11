"""Train the month-sequence BiGRU-attention MPDD proxy."""

import shutil
import time

import numpy as np
import pandas as pd
import torch
from torch import nn

from .mpdd import RUN, seq


class MPDDProxy(nn.Module):
    def __init__(self, n_weather, n_static, width=64, layers=2):
        super().__init__()
        self.recurrent=nn.GRU(n_weather,width,num_layers=layers,dropout=.1,batch_first=True,bidirectional=True)
        self.attention=nn.Sequential(nn.Linear(width*2,width),nn.Tanh(),nn.Linear(width,1))
        self.output=nn.Sequential(nn.Linear(width*2+n_static,width),nn.GELU(),nn.Dropout(.1),nn.Linear(width,2))

    def forward(self, weather, context):
        state,_=self.recurrent(weather)
        weights=self.attention(state).softmax(dim=1)
        pooled=(weights*state).sum(dim=1)
        return self.output(torch.cat((pooled,context),dim=-1))


def fit_attention(wx,static,truth,train,validation,args,dest):
    rng=np.random.default_rng(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(2)
    device=torch.device(args.device)
    if device.type=="cuda":
        torch.cuda.set_per_process_memory_fraction(.2)
    is_transfer=args.split in ("temporal","spatial","joint")
    assert not is_transfer or args.bigru_layers==2, "Use the locked two-layer transfer representative."
    locked_epochs=None
    if is_transfer:
        prior=RUN/"bigru_dev_time_2_s42"/"parameters.pt"
        assert prior.exists(), "A development checkpoint must precede transfer."
        training_choice=torch.load(prior,map_location="cpu",weights_only=False)
        locked_epochs=max(10,int(training_choice["best_epoch"]))
        validation=train[:0]
    valid_ids=rng.choice(len(validation),size=min(32_000,len(validation)),replace=False)
    evaluation=validation[np.sort(valid_ids)]
    a,b=seq(wx,static,train)
    x_mu=a.mean(axis=(0,1));x_sd=np.maximum(a.std(axis=(0,1)),1e-5)
    s_mu=b.mean(axis=0);s_sd=np.maximum(b.std(axis=0),1e-5)
    t,g=train.T;y=truth[t,g]
    y_mu=y.mean(axis=0);y_sd=np.maximum(y.std(axis=0),1e-5)
    network=MPDDProxy(a.shape[-1],b.shape[-1],layers=args.bigru_layers).to(device)
    opt=torch.optim.AdamW(network.parameters(),lr=.001)
    loss_fn=nn.SmoothL1Loss()
    def to_torch(x):
        return torch.as_tensor(x,dtype=torch.float32,device=device)
    train_weather=(a-x_mu)/x_sd
    train_static=(b-s_mu)/s_sd
    train_y=(y-y_mu)/y_sd
    del a,b
    def predict(ids):
        network.eval()
        values=[]
        with torch.no_grad():
            for current in np.array_split(ids,max(1,int(np.ceil(len(ids)/512)))):
                wx_input,stat_input=seq(wx,static,current)
                p=network(to_torch((wx_input-x_mu)/x_sd),to_torch((stat_input-s_mu)/s_sd))
                values.append(np.clip(p.cpu().numpy()*y_sd+y_mu,0,100))
        return np.concatenate(values)
    first_transfer=RUN/"bigru_temporal_s42"
    if is_transfer and args.split!="temporal" and (first_transfer/"receipt.json").exists():
        recorded=torch.load(first_transfer/"parameters.pt",map_location="cpu",weights_only=False)
        # Same sorted training origins, scale and selection budget across
        # all three transfer arms. Read the same model for fair comparisons.
        np.testing.assert_allclose(recorded["weather_center"],x_mu)
        np.testing.assert_allclose(recorded["target_center"],y_mu)
        network.load_state_dict(recorded["state_dict"])
        shutil.copy2(first_transfer/"parameters.pt",dest/"parameters.pt")
        shutil.copy2(first_transfer/"training_curve.csv",dest/"training_curve.csv")
        return predict
    obs=truth[evaluation[:,0],evaluation[:,1]]
    best=np.inf;best_state=None;last=0;trace=[]
    for epoch in range(1,(locked_epochs or 40)+1):
        begin=time.monotonic();network.train()
        losses=[]
        for j in np.array_split(rng.permutation(len(train)),max(1,int(np.ceil(len(train)/512)))):
            opt.zero_grad(set_to_none=True)
            est=network(to_torch(train_weather[j]),to_torch(train_static[j]))
            loss=loss_fn(est,to_torch(train_y[j]))
            assert torch.isfinite(loss)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(network.parameters(),2)
            opt.step()
            losses.append(float(loss.detach()))
        if is_transfer:
            trace.append({"epoch":epoch,"masked_huber":np.mean(losses),"seconds":time.monotonic()-begin})
            print("T4_BIGRU_FIXED_TRANSFER_EPOCH",epoch,locked_epochs,round(trace[-1]["seconds"],2),flush=True)
            continue
        err=np.abs(predict(evaluation)-obs)
        score=float((err/y_sd).mean())
        trace.append({"epoch":epoch,"masked_huber":np.mean(losses),"valid_standardized_mae":score,
          "valid_fd_mae_pp":err[:,0].mean(),"valid_sd_mae_pp":err[:,1].mean(),"seconds":time.monotonic()-begin})
        if score<best-1e-5:
            best=score;last=epoch
            best_state={name:value.detach().cpu().clone() for name,value in network.state_dict().items()}
        print("T4_BIGRU_EPOCH",epoch,round(score,5),round(trace[-1]["seconds"],2),flush=True)
        if epoch>=10 and epoch-last>=6:
            break
    if is_transfer:
        best_state={name:value.detach().cpu().clone() for name,value in network.state_dict().items()}
        last=locked_epochs
    assert best_state is not None
    pd.DataFrame(trace).to_csv(dest/"training_curve.csv",index=False)
    torch.save({"state_dict":best_state,"weather_center":x_mu,"weather_scale":x_sd,"static_center":s_mu,
                "static_scale":s_sd,"target_center":y_mu,"target_scale":y_sd,"best_epoch":last,
                "device":args.device,"train_rows":len(train),"parameters":sum(x.numel() for x in network.parameters()),
                "peak_cuda_bytes":torch.cuda.max_memory_allocated() if device.type=="cuda" else 0},
               dest/"parameters.pt")
    network.load_state_dict(best_state)
    return predict





