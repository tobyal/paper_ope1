"""Continue R02 from completed input phases; log and preserve each checkpoint."""
import datetime as dt
import fcntl
import json
import subprocess
import sys
import time

import psutil

from common import ROOT, json_atomic, sha
from confirmation_hydro import RUN, registration


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def wait_inputs():
    checks=(("hydro_ready.json","hydro_process.json","confirmation_hydro.py"),
            ("eco_ready.json","eco_process.json","confirmation_gpp.py"))
    deadline=time.monotonic()+7200
    while not all((RUN/ready).exists() for ready,_,_ in checks):
        if time.monotonic()>=deadline:
            raise TimeoutError("Input tasks exceeded the wait window")
        for ready,process,script in checks:
            if (RUN/ready).exists():
                continue
            pid=json.loads((RUN/process).read_text())["pid"]
            try:
                p=psutil.Process(pid)
                active=script in p.cmdline() and p.status()!=psutil.STATUS_ZOMBIE
            except psutil.NoSuchProcess:
                active=False
            if not active:
                raise RuntimeError(f"{script} stopped before writing {ready}")
        time.sleep(15)


def run():
    registration()
    with (RUN/".runner.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        status=RUN/"runtime.json"
        json_atomic(status,{"utc":now(),"phase":"inputs","status":"WAITING"})
        wait_inputs()
        for phase,receipt,args in [("estimates","events_ready.json",["confirmation_gpp.py","outcomes"]),
                                     ("report","complete.json",["confirmation_report.py"])]:
            if (RUN/receipt).exists():
                continue
            name=f"confirmation_{phase}_{int(time.time())}.log"
            state={"utc":now(),"phase":phase,"status":"RUNNING","log":"logs/"+name,
                   "code_sha256":sha(ROOT/args[0]),"command":[sys.executable,"-u",*args]}
            json_atomic(status,state)
            with (ROOT/state["log"]).open("xb") as out:
                result=subprocess.run(state["command"],cwd=ROOT,stdout=out,stderr=subprocess.STDOUT)
            state.update(finished_utc=now(),exit_code=result.returncode,
                         status="PASS" if not result.returncode and (RUN/receipt).exists() else "FAILED")
            json_atomic(status,state)
            if state["status"]!="PASS":
                raise RuntimeError(f"{phase} did not complete; see {name}")
        print("R02_COMPLETE",now(),flush=True)


if __name__=="__main__":
    run()
