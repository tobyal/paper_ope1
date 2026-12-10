"""Run existing stages in order and preserve commands, code hashes and exit status."""
import argparse
import datetime as dt
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

import psutil
from common import ROOT, META, grids, json_atomic, require_frozen, sha, parquet_atomic


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def main(mode):
    require_frozen()
    with (ROOT/"logs"/".execution.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        stages = (("pilot","discovery") if mode=="all" else (mode,))
        parquet_atomic(grids("all"), ROOT/"split_registry.parquet")
        for stage in stages:
            run=ROOT/"runs"/stage
            run.mkdir(parents=True,exist_ok=True)
            log=ROOT/"logs"/f"{stage}_attempts.jsonl"
            for filename, receipt in (
                ("hydro.py","hydro_complete.json"),("ecology.py","ecology_complete.json"),
                ("summarize.py","summary_complete.json"),("report.py","report_complete.json"),
            ):
                if (run/"tables"/receipt).exists():
                    print("REUSE_COMPLETED",stage,filename,flush=True)
                    continue
                ts=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
                output=ROOT/"logs"/f"{stage}_{Path(filename).stem}_{ts}.log"
                data={"stage":stage,"file":filename,"started_utc":now(),
                      "command":[sys.executable,"-u",filename,stage],
                      "log":str(output.relative_to(ROOT)),
                      "protocol_sha256":sha(ROOT/"protocol.json"),
                      "frozen_version_sha256":sha(META/"dataset_version.json"),
                      "source_sha256":{p.name:sha(p) for p in ROOT.glob("*.py")},
                      "server_memory_available_gib":round(psutil.virtual_memory().available/2**30,1),
                      "server_disk_available_gib":round(psutil.disk_usage(ROOT).free/2**30,1),
                      "cpu_affinity":len(os.sched_getaffinity(0)),
                      "pid":os.getpid(),"status":"RUNNING"}
                json_atomic(run/"runtime.json",data)
                print("BEGIN",stage,filename,output.name,flush=True)
                with output.open("xb") as f:
                    p=subprocess.run(data["command"],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT)
                data.update(exit_code=p.returncode,finished_utc=now(),
                            status="PASS" if p.returncode==0 else "FAILED")
                with log.open("a",encoding="utf-8") as f:
                    f.write(json.dumps(data,ensure_ascii=False)+"\n")
                json_atomic(run/"runtime.json",data)
                if p.returncode:
                    raise SystemExit(p.returncode)
                if not (run/"tables"/receipt).exists():
                    raise RuntimeError(f"{stage} {filename} exited without receipt")
            print("STAGE_COMPLETE",stage,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["pilot","discovery","all"])
    main(parser.parse_args().mode)
