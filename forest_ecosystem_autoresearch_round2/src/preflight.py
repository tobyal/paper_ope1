"""Round 2 intake, provenance, and held-out data boundary."""
import argparse
import csv
import hashlib
import importlib.metadata
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from .common import (BASE, CFG, DERIVED, EMBARGO, META, PRIOR, ROOT, SOURCE, groups, parquet_atomic,
                     provenance, read_json, save_json, sha, split_registry, verify_frozen)

LEGACY = SOURCE.parent.parent / "paper_ope1"
REPO = SOURCE.parent.parent / "paper_ope1_autoresearch_publish_20261211"


def audit_prior():
    v = verify_frozen()
    registration = read_json(ROOT / "registration.json")
    assert sha(ROOT / "experiment_matrix.yaml") == registration["matrix_sha256"]
    prior = PRIOR / "runs/completion_r03"
    receipt = read_json(prior / "final_receipt.json")
    assert receipt["status"] == "AUTORESEARCH_COMPLETE"
    manifest = prior / "tables/artifact_index.csv"
    assert sha(manifest) == receipt["artifact_index_sha256"]
    files = list(csv.DictReader(manifest.open()))
    assert len(files) == receipt["artifacts_indexed"]
    for item in files:
        p = PRIOR / item["path"]
        assert p.is_file() and p.stat().st_size == int(item["bytes"]) and sha(p) == item["sha256"], p
    core = ["Forest_Ecosystems_AutoResearch.md", "protocol.json", "confirmation_protocol.json",
            "completion_protocol.json", "extension_protocol.json", "hydro.py", "ecology.py",
            "confirmation_gpp.py", "completion_hydro.py", "extension_analysis.py"]
    lines = {name: len((PRIOR / name).read_text(encoding="utf-8-sig").splitlines()) for name in core}
    copy = ROOT / "runs/P0/prior_17_tests/prior_code"
    copy.mkdir(parents=True, exist_ok=True)
    for p in sorted(PRIOR.glob("*")):
        if p.is_file() and p.suffix in {".py", ".json"}:
            shutil.copy2(p, copy / p.name)
    test_cmd = [sys.executable, "-m", "unittest", "-v", "test_protocol", "test_confirmation",
                "test_completion", "test_extension"]
    test_log = copy.parent / "tests.log"
    with test_log.open("wb") as output:
        res = subprocess.run(test_cmd, cwd=copy, stdout=output, stderr=subprocess.STDOUT, check=False)
    assert res.returncode == 0 and "Ran 17 tests" in test_log.read_text(), test_log
    subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], check=True)
    path = ROOT / "runs/P0/prior_files_hashes/receipt.json"
    save_json(path, {"status":"PASS", "verified_legacy_files":len(files), "core_read_lines":lines,
                    "source_status":v["status"], "provenance":provenance([Path(__file__)]),
                    "legacy_source_root":str(PRIOR)})
    save_json(copy.parent / "receipt.json", {"status":"PASS", "tests":17, "command":test_cmd,
                                             "log":str(test_log.relative_to(ROOT))})
    print("P0_LEGACY_HASH_AND_TESTS",len(files),17,flush=True)


def embargo_and_splits():
    check = verify_frozen()
    grid = split_registry()
    g = groups(grid)
    parquet_atomic(grid, DERIVED / "split_registry.parquet")
    parquet_atomic(g, DERIVED / "forest_group_registry.parquet")
    assert grid.groupby("block_2").space_reserved.nunique().eq(1).all()
    pieces = []
    for y in sorted(EMBARGO):
        paths=sorted((BASE / "ecological_timeseries" / f"year={y}").glob("*.parquet"))
        assert len(paths)==46
        for p in paths:
            arrow=pq.ParquetFile(p)
            assert arrow.metadata.num_rows==47539
            pieces.append({"year":y,"path":str(p.relative_to(SOURCE)),"schema_columns":len(arrow.schema_arrow),
                           "metadata_rows":arrow.metadata.num_rows,
                           "read_scope":"footers only, target columns not decoded"})
    # Scope claims are based on executable paths and recorded accesses, not dates in prose.
    evidence={
       "Round1_pilot_and_discovery": {"ecology_years":list(range(2003,2015)),
         "receipt": read_json(PRIOR/"runs/discovery/tables/ecology_complete.json")},
       "Round1_confirmation": {"ecology_years":list(range(2003,2015))+list(range(2017,2021)),
          "eco_receipt":read_json(PRIOR/"runs/confirmation_r02/eco_ready.json"),
          "2015_2016":read_json(PRIOR/"runs/confirmation_r02/internal_contract.json")},
       "Round1_R03_R04": {"ecology":"Prior discovery and confirmed datasets; 1991–2020 nationwide water is separately open.",
                          "r04_features":read_json(PRIOR/"runs/extension_r04/features_complete.json")},
       "Stage1C":{"scope":"Production aggregation and QA accessed ecological source files; these checks do not establish scientific target separation for all prior projects."},
       "historical_scope":{"state":"UNPROVEN_OUTSIDE_ARCHIVED_RUNS",
           "notes":"Archives show synthetic/analysis specifications with 2015/2016 labels, and early real pilots. Until verified locally and in older histories, no fresh independent status is assumed."},
    }
    proof = {"status":"PASS_POLICY_GUARD", "source_status":check["status"],"strict_embargo_years":sorted(EMBARGO),
              "clean_confirmation_status":"UNVERIFIED_KEEP_SEALED", "past_scientific_reads":evidence,
              "source_footers":pieces,"provenance":provenance([Path(__file__)]),
              "fold_grid_counts":{str(k):int(v) for k,v in grid.development_fold.value_counts().items()},
              "non_r2_holdout_status":"PREVIOUSLY_OPENED_TRANSFER"}
    save_json(ROOT/"runs/P1/provenance_embargo/receipt.json",proof)
    for name,payload in [
        ("temporal_development_2",CFG["splits"]["temporal_development"]),
        ("spatial_development_3",proof["fold_grid_counts"]),
    ]:
        save_json(ROOT/f"runs/P1/{name}/receipt.json",{"status":"PASS","split":payload})
    print("P1_EMBARGO_SEALED",len(pieces),proof["fold_grid_counts"],flush=True)


def environment():
    out={}
    for tool in ("nvidia-smi","git"):
        args=([tool,"--query-gpu=index,name,memory.total,memory.free,utilization.gpu","--format=csv,noheader"]
              if tool=="nvidia-smi" else [tool,"version"])
        p=subprocess.run(args,capture_output=True,text=True,timeout=12)
        out[tool]={"exit":p.returncode,"stdout":p.stdout.strip()}
    import psutil
    out.update({"python":sys.executable,"version":sys.version,"cpu_affinity":len(os.sched_getaffinity(0)),
                "available_ram_gib":round(psutil.virtual_memory().available/2**30,1),
                "filesystem_free_gib":round(psutil.disk_usage(ROOT).free/2**30,1),
                "packages":{p:importlib.metadata.version(p) for p in
                            ("numpy","pandas","pyarrow","scipy","PyYAML","matplotlib","psutil")}})
    save_json(ROOT/"environment_data.json",out)
    print("R2_ENVIRONMENT_CAPTURED",out["cpu_affinity"],out["available_ram_gib"],
          out["filesystem_free_gib"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["P0","P1","environment"])
    {"P0":audit_prior,"P1":embargo_and_splits,"environment":environment}[parser.parse_args().command]()
