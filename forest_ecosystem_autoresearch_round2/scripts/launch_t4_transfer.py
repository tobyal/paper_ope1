"""Freeze the T4 tree choice on development folds before transfer."""
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import pandas as pd
from src.common import save_json,sha
from src.mpdd import RUN,SPLITS

if __name__=="__main__":
    observed={}
    for model in ("xgb3","xgb6"):
        paths=[RUN/f"{model}_{f}_s42/metrics.csv" for f in SPLITS]
        assert all(path.exists() for path in paths)
        scores=[pd.read_csv(p).query('scope=="national"').mae_pp.mean() for p in paths]
        observed[model]=(float(sum(scores)/len(scores)),{str(p.relative_to(ROOT)):sha(p) for p in paths})
    selected=min(observed,key=lambda model:observed[model][0])
    save_json(RUN/"pretransfer_model_selection.json",{"selected":selected,"models":observed,
              "criterion":"Unweighted mean discovery-fold MAE across FD and SD, before transfer.",
              "transfer":["temporal","spatial","joint"]})
    for split in ("temporal","spatial","joint"):
        for model in ("calendar","ridge",selected):
            print("T4_TRANSFER_RUN",split,model,flush=True)
            subprocess.run([sys.executable,"-u","-m","src.mpdd","fit","--model",model,"--split",split],
                           cwd=ROOT,check=True)
