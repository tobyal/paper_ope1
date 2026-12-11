"""Audit durable execution evidence without treating pilots or partial modules as completion."""
import csv
from collections import Counter
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from src.common import ROOT, META, now, read_json, save_json, sha, verify_frozen

REGISTRY=ROOT/"experiment_status.csv"
FINAL_STATES={"EXECUTED","EXECUTED_NULL","NOT_APPLICABLE_SCIENTIFIC"}


def audit():
    verify_frozen()
    with REGISTRY.open(newline="",encoding="utf-8") as f:
        registered=list(csv.DictReader(f))
    distinct={(r["experiment_id"],r["subtask_id"]) for r in registered}
    assert len(distinct)==len(registered)==200
    assert len(set(x[0] for x in distinct))==48
    proof=[]
    for r in registered:
        key=(r["experiment_id"],r["subtask_id"])
        f=ROOT/"runs"/key[0]/key[1]/"receipt.json"
        if not f.exists():
            continue
        contents=read_json(f)
        if contents.get("status") in {"PASS","PASS_POLICY_GUARD"}:
            proof.append({"experiment":key[0],"subtask":key[1],"file":str(f.relative_to(ROOT)),
                          "status":contents["status"],"sha256":sha(f)})
    excluded={"raw_data","weights"}
    receipts={str(f.parent.relative_to(ROOT)):read_json(f).get("status")
              for f in sorted((ROOT/"runs").rglob("receipt.json"))}
    selected=[ROOT/"experiment_matrix.yaml",ROOT/"registration.json",REGISTRY]
    for glob in ("configs/*.yaml","configs/*.lock.txt","src/*.py","scripts/*.py","tests/*.py","reports/*.md","tables/*.csv","figures/*.png",
                 "runs/P3/*/*_schema.json","runs/**/receipt.json",
                 "data_derived/V1_HYDRO/events/*.json","data_derived/T4_MPDD_MONTHLY/receipt.json"):
        selected.extend(ROOT.glob(glob))
    outfile=ROOT/"artifact_index.csv"
    with outfile.with_suffix(".tmp").open("w",encoding="utf-8",newline="") as s:
        w=csv.writer(s)
        w.writerow(["artifact","bytes","sha256"])
        for f in sorted(set(selected)):
            if f.is_file() and not excluded.intersection(f.parts):
                w.writerow([str(f.relative_to(ROOT)),f.stat().st_size,sha(f)])
    outfile.with_suffix(".tmp").replace(outfile)
    pending=[{"experiment":r["experiment_id"],"subtask":r["subtask_id"],"state":r["state"]}
             for r in registered if r["state"] not in FINAL_STATES]

    full=not pending and len(proof)==len(registered)
    result={"audit_utc":now(),"status":"ELIGIBLE_FOR_FINAL_INDEPENDENT_AUDIT" if full else "RUN_IN_PROGRESS",
            "registered_major_tasks":48,"registered_subtasks":len(registered),
            "registered_states":dict(Counter(r["state"] for r in registered)),
            "task_specific_pass_receipts":proof,"unresolved":pending,"pending_receipts":receipts,
            "frozen_version_sha256":sha(META/"dataset_version.json"),
            "reg_sha256":sha(ROOT/"experiment_matrix.yaml"),
            "scope":"Current progress and hashed inventory of compact artifacts. Scientific final audit still requires full registered scope, matched targets, trained parameters, and verified final sources."}
    save_json(ROOT/"runs/progress_snapshot.json",result)
    return result


if __name__=="__main__":
    d=audit()
    print(d["status"],d["registered_states"],len(d["task_specific_pass_receipts"]),flush=True)


