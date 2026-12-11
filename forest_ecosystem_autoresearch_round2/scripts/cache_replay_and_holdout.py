"""Replay the supported cache entry point and retain a sealed-year replacement protocol."""
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import CFG, ROOT, provenance, read_json, save_json, sha, verify_frozen
from src.sequence_data import PACK

OUT=ROOT/"runs/review_round2"


def main():
    verify_frozen()
    OUT.mkdir(exist_ok=True,parents=True)
    paths=[PACK/"receipt.json",ROOT/"runs/P2/V2_EVENT/receipt.json",ROOT/"runs/P2/V1_HYDRO/receipt.json",
           ROOT/"runs/P2/V3_PANEL/receipt.json",ROOT/"runs/P2/V4_PAIR/receipt.json"]
    before={str(f.relative_to(ROOT)):sha(f) for f in paths}
    p=subprocess.run([sys.executable,"-m","src.sequence_data"],cwd=ROOT,capture_output=True,text=True,check=True)
    assert "SEQUENCE_REUSE" in p.stdout
    for path,digest in before.items():
        assert sha(ROOT/path)==digest
    save_json(OUT/"cache_replay.json",{"status":"PASS","unchanged_receipts":len(before),"hashes":before,
                "command":p.args,"stdout":p.stdout.strip(),
                "coverage":"Restarted the sequence pack against the existing immutable cache and verified all view receipts.",
                "provenance":provenance([Path(__file__)])})
    check=read_json(ROOT/"runs/P1/provenance_embargo/receipt.json")
    assert check["clean_confirmation_status"]=="UNVERIFIED_KEEP_SEALED" and check["strict_embargo_years"]==[2015,2016]
    save_json(OUT/"confirmation_replacement.json",{"status":"PASS_POLICY_GUARD","scope":"Protocol for a genuinely unseen external dataset, not a study result.",
         "original_target_years_sealed":[2015,2016],"because":check["clean_confirmation_status"],
         "eligible_external_test":"First independently acquired at least three consecutively available calendar years after the 2020 freeze. Verify scientific non-access from complete access log, signed asset versions and hash manifest; roll forward a common frozen sensor crosswalk and lawful strictly prior forest identity. An independent tower/remote-sensing product can be a separate pre-registered test estimand.",
         "candidate_rules":["At most two distinct observational hypotheses, or one and one predictive contrast, without using external target outcomes for selection.",
                           "Freeze the cohort, endpoint and units, expected direction if warranted, minimum practical effect defined by the development-only review, fold/weights and missing masks in a timestamped preregistration before outcome lookup.",
                           "Train/choose sources and parameters on lawful development only. Confirm with blocked spatial and year uncertainty and predeclared family correction. Publish all candidate signs and rejections after one gated run.",
                           "If no representative candidate or three supported years are eligible, keep both external and original sealed outcomes unread and document the concrete support audit."],
         "baseline_training_period":CFG["splits"]["discovery"],"missing_targets_imputed":False,
         "currently_scored_external_targets":0,"provenance":provenance([Path(__file__)])})
    print("P3_CACHE_REPLAY_AND_H04_EMBARGO",len(before),flush=True)


if __name__=="__main__":
    main()
