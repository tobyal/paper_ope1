"""Start all remaining history/output-design jobs with the shared cache."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import ROOT, save_json

OUT=ROOT/"logs/resume"
RESULTS=ROOT/"runs/E02_F08_history"
POLICIES=("current","short_water","long_water","ecology","disturbance","shuffle")


def run(name,args,visible):
    env=os.environ|{"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"2","MKL_NUM_THREADS":"1","CUDA_VISIBLE_DEVICES":visible}
    path=OUT/(name+"_"+datetime.now().strftime("%H%M%S%f")+".log")
    with path.open("w",encoding="utf-8") as log:
        cp=subprocess.run([sys.executable,"-u","-m","src.history_resume",*args],cwd=ROOT,env=env,
                          stdout=log,stderr=subprocess.STDOUT)
    print("HISTORY_JOB_EXIT",name,cp.returncode,str(path.relative_to(ROOT)),flush=True)
    return {"name":name,"returncode":cp.returncode,"log":str(path.relative_to(ROOT))}


def ready_gpu(requested, min_free):
    if requested=="cpu":
        return "", "cpu"
    while True:
        q=subprocess.check_output(["nvidia-smi","--query-gpu=index,memory.free,utilization.gpu",
                                   "--format=csv,noheader,nounits"],text=True)
        for line in q.splitlines():
            i,free,use=map(int,line.split(","))
            if str(i)==requested and free>=min_free and use<=25:
                return str(i),"cuda:0"
        print("HISTORY_QUEUE_WAIT_GPU",requested,time.strftime("%H:%M:%S"),flush=True)
        time.sleep(45)


def jobs():
    result=[]
    for mode in ("all_joint","metric_separated","forest_separated","pair_consistency"):
        result.append(("T2","gru",mode,"disturbance",24,24))
    for task in ("T2","T3"):
        for arch in ("gru","tcn"):
            for policy in POLICIES:
                result.append((task,arch,"all_joint",policy,24,24))
        for h,eco in ((12,12),(46,4),(46,12),(46,24),(46,46)):
            result.append((task,"gru","all_joint","disturbance",h,eco))
    return tuple(dict.fromkeys(result))


def fit(job, gpu, min_free):
    task,arch,mode,policy,h,eco=job
    dest=RESULTS/task/f"{arch}_{mode}_{policy}_h{h}_eco{eco}"
    if (dest/"receipt.json").exists():
        return {"name":str(dest.relative_to(ROOT)),"returncode":0,"reused":True}
    name=f"e02_{task}_{arch}_{mode}_{policy}_h{h}_eco{eco}"
    visible,device=ready_gpu(gpu,min_free)
    cmd=["deep","--task",task,"--arch",arch,"--mode",mode,"--policy",policy,
         "--history",str(h),"--eco",str(eco),"--device",device]
    receipt=run(name,cmd,visible)
    return {**receipt,"weights_ready":(dest/"receipt.json").exists()}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--gpu",default="2")
    p.add_argument("--min-free",type=int,default=16000)
    p.add_argument("--deep-workers",type=int,default=1)
    p.add_argument("--reverse",action="store_true")
    p.add_argument("--receipt-name",default="queue_receipt.json")
    p.add_argument("--skip-existing-tabular",action="store_true")
    args=p.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    cache=run("e02_cache",["cache"],"")
    if cache["returncode"]:
        raise SystemExit(cache["returncode"])
    assert args.deep_workers >= 1 and (args.gpu=="cpu" or args.deep_workers==1)
    queue=jobs()[::-1] if args.reverse else jobs()
    with ThreadPoolExecutor(max_workers=args.deep_workers+2) as pool:
        tabs=[] if args.skip_existing_tabular else [
            pool.submit(run,"e02_tab_"+task,["tabular","--task",task],"") for task in ("T2","T3")]
        deep=list(pool.map(lambda item:fit(item,args.gpu,args.min_free),queue))
        tab=[x.result() for x in tabs]
    save_json(RESULTS/args.receipt_name,{"deep":deep,"tabular":tab,"cache":cache,
       "status":"PROCESSES_EXITED","successful":sum(x["returncode"]==0 for x in deep+tab),
       "failures":sum(x["returncode"]!=0 for x in deep+tab)})


if __name__=="__main__":
    main()


