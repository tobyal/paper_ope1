"""Resumable task dispatcher; only task-specific evidence can change status."""
import argparse
import csv
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import BASE, META, ROOT, now, read_json, save_json, sha

TASKS={
    "P0":("src.preflight","P0"),
    "P0.independent_20_source_recomputations":("src.prior_audit",),
    "P1":("src.preflight","P1"),
    "P2.V1_HYDRO":("src.hydro","prepare"),
    "P2.V3_PANEL":("src.panel","panel"),
    "P2.V4_PAIR":("src.panel","pair"),
    "P2.V2_EVENT":("src.event_view","build"),
    "A":("src.events",),
    "P3.schema_units_keys":("src.view_contracts",),
    "A05":("src.exposure_history",),
    "B04":("src.ecology_stats","panel"),
    "B05.sif_grid_support_and_comparison":("src.sif_audit",),
    "F01.T1_R04_mean_ridge_quadratic":("src.event_models","bridge"),
}


def replay(job):
    """Resolve the registered result without scheduling a completed experiment."""
    keys=supported_keys(job)
    records=[]
    if not keys:
        raise SystemExit(f"Unknown registered task: {job}")
    for major,sub in keys:
        p=ROOT/"runs"/major/sub/"receipt.json"
        if not p.is_file():
            records.append({"experiment":major,"subtask":sub,"state":"PENDING"})
            continue
        proof=read_json(p)
        verified=proof.get("status") in ("PASS","PASS_POLICY_GUARD")
        evidence_count=0
        for evidence in proof.get("evidence",[]):
            if not isinstance(evidence,dict) or not {"path","bytes"}<=set(evidence):
                continue
            parent=Path(evidence["path"])
            parent=parent if parent.is_absolute() else ROOT/parent
            verified=verified and parent.is_file() and parent.stat().st_size==evidence["bytes"]
            if verified and evidence.get("sha256"):
                verified=sha(parent)==evidence["sha256"]
            evidence_count+=1
        records.append({"experiment":major,"subtask":sub,
                        "state":"VERIFIED" if verified else "EVIDENCE_NEEDS_REVIEW",
                        "receipt":str(p.relative_to(ROOT)),"sources_checked":evidence_count})
    print(json.dumps(records,ensure_ascii=False,indent=2),flush=True)
    return all(r["state"]=="VERIFIED" for r in records)


def publish_state(updates):
    p=ROOT/"experiment_status.csv"
    with (ROOT/".status.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        with p.open(newline="",encoding="utf-8") as f:
            reader=csv.DictReader(f);fields=reader.fieldnames;rows=list(reader)
        for r in rows:
            change=updates.get((r["experiment_id"],r["subtask_id"]))
            if change:
                r.update({k:v for k,v in change.items() if k in r})
        tmp=p.with_suffix(".tmp")
        with tmp.open("w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
        tmp.replace(p)


def supported_keys(job):
    with (ROOT/"experiment_status.csv").open(newline="",encoding="utf-8") as f:
        return [(r["experiment_id"],r["subtask_id"]) for r in csv.DictReader(f)
                if (r["experiment_id"]==job or f'{r["experiment_id"]}.{r["subtask_id"]}'==job
                    or (len(job)==1 and r["experiment_id"].startswith(job)))]


def run(job):
    if job not in TASKS:
        raise SystemExit(f"{job} has no installed execution implementation; its plan remains PENDING.")
    module,*args=TASKS[job]
    root=ROOT/"runs"/"_jobs"/job
    root.mkdir(parents=True,exist_ok=True)
    with (root/".job.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        keys=supported_keys(job)
        receipt=root/"process.json"
        stamp=now().replace(":","").replace(".","-")
        log=ROOT/"logs"/f"{job}_{stamp}.log"
        source=ROOT/(module.replace(".","/")+".py")
        if not source.is_file():
            raise FileNotFoundError(f"{job} has no installed execution module")
        if job=="P0":
            keys=[x for x in keys if x[1]!="independent_20_source_recomputations"]
        if job=="P1":
            keys=[x for x in keys if x[1]!="inject_future_leakage_tests"]
        cmd=[sys.executable,"-u","-m",module,*args]
        entry={"started_utc":now(),"command":" ".join(cmd),"log_path":str(log.relative_to(ROOT)),
               "data_sha256":sha(META/"dataset_version.json"),"code_sha256":sha(source)}
        active=entry|{"state":"RUNNING"}
        publish_state({x:active for x in keys})
        save_json(receipt,active|{"pid":os.getpid()})
        env=os.environ.copy()
        for n in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","GDAL_NUM_THREADS"):
            env.setdefault(n,"1")
        with log.open("wb") as output:
            p=subprocess.run(cmd,cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,env=env)
        update={}
        for major,sub in keys:
            proof=ROOT/"runs"/major/sub/"receipt.json"
            sf=read_json(proof) if proof.exists() else {}
            state="EXECUTED" if sf.get("status") in {"PASS","PASS_POLICY_GUARD"} else (
                "FAILED_RETRYABLE" if p.returncode else "PENDING")
            update[(major,sub)]=entry|{"finished_utc":now(),"state":state,
                "result_path":str(proof.relative_to(ROOT)) if proof.exists() else "",
                "eligible_targets":sf.get("rows",sf.get("eligible_targets","")),
                "reason":"" if state=="EXECUTED" else "No task-specific completion receipt. See execution log."}
        publish_state(update)
        save_json(receipt,entry|{"finished_utc":now(),"exit_code":p.returncode,"pid":os.getpid(),
                                  "state":"PROCESS_EXITED" if p.returncode==0 else "FAILED_RETRYABLE"})
        print(job,p.returncode,log,flush=True)
        if p.returncode:
            raise SystemExit(p.returncode)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("--subtask")
    parser.add_argument("--replay", action="store_true")
    cli=parser.parse_args()
    qualified=f"{cli.job}.{cli.subtask}" if cli.subtask else cli.job
    if cli.replay or qualified not in TASKS:
        raise SystemExit(0 if replay(qualified) else 2)
    run(qualified)


