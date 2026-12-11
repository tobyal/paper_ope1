"""Prepare legal sequence arrays and run independent real-model pilot jobs."""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import CFG,DERIVED,ROOT,now,read_json,save_json,sha
from run import publish_state

MODEL_PY=Path(CFG["sources"]["round1"]).parent/"paper_ope1/.venv/bin/python"
PILOTS=[("T2","gru"),("T3","lstm"),("T2","bigru_attn"),("T2","tcn"),("T3","patch"),("T3","grud")]


def available():
    result=subprocess.run(["nvidia-smi","--query-gpu=index,uuid,memory.free,utilization.gpu",
       "--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=10)
    if result.returncode:
        return []
    ret=[]
    for line in result.stdout.splitlines():
        index,uuid,mib,util=[x.strip() for x in line.split(",")]
        if int(mib)>=CFG["training"]["gpu_minimum_free_mib"] and int(util)<=CFG["training"]["gpu_maximum_initial_utilization_percent"]:
            ret.append((int(mib),uuid))
    return [x[1] for x in sorted(ret,reverse=True)]


def wait_panel():
    marker=ROOT/"runs/P2/V3_PANEL/receipt.json"
    limit=time.monotonic()+7200
    while not marker.exists() and time.monotonic()<limit:
        process=ROOT/"runs/_jobs/P2.V3_PANEL/process.json"
        if process.exists() and read_json(process)["state"]=="FAILED_RETRYABLE":
            raise RuntimeError("Panel producer reported a retryable failure")
        time.sleep(10)
    if not marker.exists():
        raise RuntimeError("No verified V3 panel receipt")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--concurrent",type=int,default=2)
    parser.add_argument("--mode",choices=["pilot","development","replication","ablations","spatial_remaining"],default="pilot")
    parser.add_argument("--cpu-only",action="store_true")
    a=parser.parse_args()
    wait_panel()
    with (ROOT/"logs/sequence_array_pack.log").open("ab") as out:
        subprocess.run([sys.executable,"-u","-m","src.sequence_data"],cwd=ROOT,stdout=out,
                       stderr=subprocess.STDOUT,check=True)
    families=PILOTS if a.mode=="pilot" else [
        (t,arch) for t in ("T2","T3") for arch in ("mlp","gru","lstm","tcn","patch","grud")
    ]+[("T2","bigru_attn")]
    if a.mode=="spatial_remaining":
        jobs=[(task,arch,fold,42,64,24,8,"age") for fold in ("dev_space_1","dev_space_2") for task,arch in families]
    elif a.mode=="replication":
        jobs=[(task,arch,fold,seed,width,24,8,"age") for fold,seed,width in
              [("dev_time_1",2026,128),("dev_space_0",3407,64)] for task,arch in families]
    elif a.mode=="ablations":
        jobs=[(t,m,"dev_time_2",42,64,24,8,mode) for t in ("T2","T3")
              for m in ("gru","tcn","patch") for mode in ("none","fill","mask")]
        jobs.extend(("T2",m,"dev_time_2",42,64,24,1,"age") for m in ("mlp","gru","lstm","tcn","patch","grud","bigru_attn"))
    else:
        jobs=[(t,m,"dev_time_2",42,64,24,8,"age") for t,m in families]
    results=[];running={}
    for task,arch,fold,seed,width,history,horizon,input_mode in jobs:
        if a.mode in ("pilot","development"):
            name=f"{a.mode}_{task}_{arch}_dt2_s42_w64"
        else:
            name=f"{a.mode}_{task}_{arch}_{fold}_s{seed}_w{width}_h{history}_lead{horizon}_{input_mode}"
        already=ROOT/"runs/sequence"/name/"receipt.json"
        if already.exists():
            results.append((name,0));continue
        while True:
            for gpu,record in list(running.items()):
                proc,run_id,log=record
                code=proc.poll()
                if code is not None:
                    log.close()
                    results.append((run_id,code))
                    print("SEQUENCE_JOB_EXIT",run_id,code,flush=True)
                    del running[gpu]
            physical=[] if a.cpu_only else available()
            candidates=[gpu for gpu in physical if gpu not in running]
            if (a.cpu_only or not physical) and len(running)<a.concurrent:
                cpu=[f"cpu{i}" for i in range(a.concurrent) if f"cpu{i}" not in running]
                if cpu:
                    gpu=cpu[0];device="cpu";break
            if len(running)<a.concurrent and candidates:
                gpu=candidates[0];device="cuda:0";break
            if not running and not candidates:
                gpu="cpu";device="cpu";break
            time.sleep(15)
        env=dict(os.environ,OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",
                 CUDA_VISIBLE_DEVICES=gpu if not gpu.startswith("cpu") else "")
        epochs=10 if a.mode in ("pilot","spatial_remaining") else 40
        cap=24000 if a.mode=="pilot" else 36000 if a.mode=="spatial_remaining" else 120000
        val_cap=5000 if a.mode=="pilot" else 20000
        cmd=[str(MODEL_PY),"-u","-m","src.sequence_models","--task",task,"--model",arch,
             "--run-id",name,"--device",device,"--epochs",str(epochs),"--train-cap",str(cap),
             "--validation-cap",str(val_cap),"--fold",fold,"--seed",str(seed),
             "--width",str(width),"--history",str(history),"--horizon",str(horizon),"--history-mode",input_mode]
        if a.mode=="pilot":
            cmd.append("--pilot")
        log_path=ROOT/"logs"/f"sequence_{name}_{int(time.time())}.log"
        log=log_path.open("xb")
        proc=subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        running[gpu]=(proc,name,log)
        print("SEQUENCE_JOB_STARTED",name,gpu,proc.pid,str(log_path.relative_to(ROOT)),flush=True)
    for gpu,(proc,run_id,log) in running.items():
        code=proc.wait();log.close()
        results.append((run_id,code))
        print("SEQUENCE_JOB_EXIT",run_id,code,flush=True)
    receipt={"mode":a.mode,"utc":now(),"results":results,"all_processes_exited":True,
             "completed_jobs":sum(code==0 for _,code in results),"full_family_matrix_complete":False}
    save_json(ROOT/f"runs/sequence/{a.mode}_summary.json",receipt)
    if a.mode=="pilot" and all(code==0 for _,code in results):
        p=ROOT/"runs/P3/stratified_real_pilot/receipt.json"
        save_json(p,{"status":"PASS","jobs":results,"scope":"Real stratified pilot; excludes full F completion."})
        publish_state({("P3","stratified_real_pilot"):{"state":"EXECUTED","finished_utc":now(),
            "result_path":str(p.relative_to(ROOT))}})


if __name__=="__main__":
    main()


