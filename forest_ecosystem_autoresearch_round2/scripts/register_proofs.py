"""Publish exact task receipts from independent background workers."""
import csv
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import now,read_json,sha,save_json
from scripts.run import publish_state

INDEPENDENT={
    ("P2","V2_EVENT"):"logs/V2_event_view.log",
    ("P3","schema_units_keys"):"logs/P3_contracts_after_V2.log",
    ("B05","sif_grid_support_and_comparison"):"logs/B05_sif_grid_support.log",
    ("F09","Moirai_legal_interface_and_real_inference"):"logs/F09_official_Moirai_real.log",
}


def run():
    updates={}
    for (major,sub),log in INDEPENDENT.items():
        proof=ROOT/"runs"/major/sub/"receipt.json"
        if not proof.exists():
            continue
        d=read_json(proof)
        if d.get("status")!="PASS":
            continue
        updates[major,sub]={"state":"EXECUTED","finished_utc":d.get("provenance",{}).get("utc",now()),
            "eligible_targets":d.get("rows",""),"result_path":str(proof.relative_to(ROOT)),"log_path":log,
            "reason":"","data_sha256":d.get("provenance",{}).get("stage1c_version_sha256","")}
    # The independent alternative ledger is already durable before the
    # remaining depths finish. Preparing this bounded receipt is deterministic.
    src=ROOT/"data_derived/V1_HYDRO/events/rootzone_alternative.json"
    if src.exists():
        meta=read_json(src)
        if meta.get("status")=="PASS":
            proof=ROOT/"runs/A02/independent_segmentation/receipt.json"
            if not proof.exists():
                save_json(proof,meta|{"source":str(src.relative_to(ROOT)),"sha256":sha(src)})
            updates["A02","independent_segmentation"]={"state":"EXECUTED","eligible_targets":meta["rows"],
                "result_path":str(proof.relative_to(ROOT)),"reason":""}
    with (ROOT/"experiment_status.csv").open(newline="",encoding="utf-8") as registry:
        for row in csv.DictReader(registry):
            key=(row["experiment_id"],row["subtask_id"])
            if key in updates or row["state"] in ("EXECUTED","EXECUTED_NULL"):
                continue
            proof=ROOT/"runs"/key[0]/key[1]/"receipt.json"
            if not proof.exists():
                continue
            receipt=read_json(proof)
            if receipt.get("status") not in ("PASS","PASS_POLICY_GUARD"):
                continue
            updates[key]={"state":"EXECUTED","result_path":str(proof.relative_to(ROOT)),
                          "eligible_targets":receipt.get("rows",""),"reason":"",
                          "finished_utc":receipt.get("provenance",{}).get("utc",now())}
    publish_state(updates)


if __name__=="__main__":
    run()

