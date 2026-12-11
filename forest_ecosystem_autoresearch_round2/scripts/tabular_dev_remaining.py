"""Additional spatial/time development fits on the shared registered sample budget."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import read_json,save_json

FOLDS=("dev_time_1","dev_space_0","dev_space_1","dev_space_2")
OUT=ROOT/"runs/review_round2/tabular_development"


def pick(task):
    result=["seasonal","persistence","ridge"]
    for family in (("xgb3","xgb6"),("rf8","rf14"),("gam4","gam6")):
        if task=="T3" and family[0]!="xgb3":
            continue
        valid={}
        for model in family:
            p=ROOT/"runs/sequence_baselines"/f"{task}_{model}_dev_time_2_s42/metrics.csv"
            h=pd.read_csv(p).query('scope=="national" and weight=="equal_grid"')
            valid[model]=h.skill_vs_seasonal.mean()
        result.append(max(valid,key=valid.get))
    return result


def run(job):
    task,fold=job
    chosen=pick(task)
    receipt=OUT/f"{task}_{fold}.json"
    if receipt.exists() and read_json(receipt)["status"]=="PASS":
        return
    name=ROOT/"logs/resume"/f"f_tabular_gates_{task}_{fold}.log"
    command=[sys.executable,"-u","-m","src.sequence_baselines","--task",task,"--fold",fold,
        "--train-cap","36000","--val-cap","20000","--models",*chosen]
    with name.open("a",encoding="utf-8") as log:
        p=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                    env=os.environ|{"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"2","MKL_NUM_THREADS":"1"})
    if p.returncode==0:
        for m in chosen:
            r=ROOT/"runs/sequence_baselines"/f"{task}_{m}_{fold}_s42/receipt.json"
            assert r.exists() and read_json(r)["evaluated_origins"]>0
    save_json(receipt,{"status":"PASS" if p.returncode==0 else "FAILED_RETRYABLE",
       "command":command,"returncode":p.returncode,"models":chosen,"log":str(name.relative_to(ROOT))})
    print("F_ADDITIONAL_DEVELOPMENT",task,fold,p.returncode,flush=True)


if __name__=="__main__":
    jobs=[(t,f) for t in ("T2","T3") for f in FOLDS]
    with ThreadPoolExecutor(max_workers=3) as x:
        list(x.map(run,jobs))
