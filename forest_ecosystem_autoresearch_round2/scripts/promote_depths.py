"""Publish verified compiled depths, then resume the original comparison runner."""
import argparse
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import pyarrow.parquet as pq
from src.common import read_json, save_json, sha

BUILD=ROOT/"data_derived/V1_HYDRO/events_compiled"
PUBLISH=BUILD.parent/"events"
LAYERS=("layer1","layer2","layer3","shallow_0_28cm")


def process_matches(pid,args):
    p=Path(f"/proc/{pid}")
    if not p.exists():
        return False
    try:
        if (p/"cwd").resolve()!=ROOT:
            return False
        parts=(p/"cmdline").read_bytes().split(b"\0")
    except FileNotFoundError:
        return False
    return all(s.encode() in parts for s in args)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--previous-pid",type=int,required=True)
    parser.add_argument("--runner-python",required=True)
    parser.add_argument("--wait",action="store_true")
    cli=parser.parse_args()
    paths=[BUILD/f"{layer}_r01.parquet" for layer in LAYERS]
    checks=[x.with_suffix(".json") for x in paths]
    if cli.wait:
        limit=time.monotonic()+7200
        while not all(f.exists() for f in checks) and time.monotonic()<limit:
            time.sleep(15)
    assert read_json(BUILD/"compiled_validation.json")["status"]=="PASS"
    for f,r in zip(paths,checks):
        meta=read_json(r)
        assert meta["status"]=="PASS" and meta["rows"]==pq.ParquetFile(f).metadata.num_rows
    # Only the child started by this project at the registered root may
    # be replaced. The workflow retains all produced receipts.
    if process_matches(cli.previous_pid,["-m","src.events"]):
        os.kill(cli.previous_pid,signal.SIGTERM)
        for _ in range(30):
            if not process_matches(cli.previous_pid,["-m","src.events"]):
                break
            time.sleep(1)
        else:
            raise RuntimeError("Existing event producer still owns the outputs")
    with (ROOT/"runs/_jobs/A/.job.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        outcomes=[]
        for value,receipt in zip(paths,checks):
            dest=PUBLISH/value.name;meta=PUBLISH/receipt.name
            if not dest.exists():
                os.link(value,dest)
            if not meta.exists():
                # If the old process had already published a parquet, the
                # numerical count must agree before assigning any proof.
                compiled=read_json(receipt)
                assert pq.ParquetFile(dest).metadata.num_rows==compiled["rows"]
                save_json(meta,compiled|{"promoted_from":str(value.relative_to(ROOT)),"sha256":sha(dest)})
            outcomes.append({"path":str(dest.relative_to(ROOT)),"rows":read_json(meta)["rows"],"sha256":sha(dest)})
        record={"status":"PASS","files":outcomes,"previous_pid":cli.previous_pid,
                "verified_equivalence":str((BUILD/"compiled_validation.json").relative_to(ROOT))}
        save_json(BUILD/"promotion.json",record)
        print("A03_COMPILED_CASES_PROMOTED",[(p["rows"]) for p in outcomes],flush=True)
    subprocess.run([cli.runner_python,"-u","scripts/run.py","A"],cwd=ROOT,check=True)


if __name__=="__main__":
    main()

