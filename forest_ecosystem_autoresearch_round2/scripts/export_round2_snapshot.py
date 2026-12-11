"""Build a compact, locally inspectable report snapshot from completed outputs."""

import argparse
import json
import re
import sys
import tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.common import sha

REPORTS=ROOT/"reports"
MACHINE_PATHS=("experiment_matrix.yaml","experiment_status.csv","registration.json","artifact_index.csv",
               "final_receipt.json","runs/progress_snapshot.json","runs/review_round2/itemized_acceptance.csv")
SCIENTIFIC_LOGS=("logs/resume/final_protocol_tests.log","runs/P0/prior_17_tests/tests.log","logs/resume/f_gam_equivalence.log")


def safe_ref(report, target):
    if not target.startswith(("./","../")):
        return None
    live=(report.parent/target).resolve()
    return live if live.is_relative_to(ROOT) else None


def files(final):
    paths=set()
    for scope,extension in (("reports",".md"),("tables",".csv"),("figures",".png")):
        paths.update(p for p in (ROOT/scope).glob("*"+extension) if p.is_file())
    paths.update((ROOT/"configs").glob("*.lock.txt"))
    refs=list(paths)
    for report in (p for p in refs if p.suffix==".md"):
        raw=report.read_text(encoding="utf-8-sig")
        for target in re.findall(r"\]\(([^)#]+)",raw):
            file=safe_ref(report,target)
            if file and file.is_file() and file.stat().st_size<=64*1024**2:
                paths.add(file)
            elif file and file.is_dir() and file.is_relative_to(ROOT/"runs/F_stratified"):
                paths.update(p for p in file.rglob("*.csv") if p.is_file())
                paths.update(p for p in file.rglob("receipt.json") if p.is_file())
    paths.update(p for s in MACHINE_PATHS+SCIENTIFIC_LOGS if (p:=ROOT/s).is_file())
    if final:
        assert ROOT/"final_receipt.json" in paths and REPORTS/"final_autoresearch_round2.md" in paths
        release=json.loads((ROOT/"final_receipt.json").read_text(encoding="utf-8"))
        assert release["completed_subtasks"]==200 and release["unresolved_subtasks"]==0
        for name,digest in release["artifacts"].items():
            path=(ROOT/name).resolve()
            assert path.is_relative_to(ROOT) and path.is_file()
            assert sha(path)==digest, path
            paths.add(path)
        inspect=json.loads((ROOT/"runs/progress_snapshot.json").read_text(encoding="utf-8"))
        assert len(inspect["task_specific_pass_receipts"])==200
        for row in inspect["task_specific_pass_receipts"]:
            path=(ROOT/row["file"]).resolve()
            assert path.is_relative_to(ROOT) and path.is_file()
            assert sha(path)==row["sha256"], path
            paths.add(path)
    return paths


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--final",action="store_true")
    args=p.parse_args()
    included=sorted(files(args.final))
    dest=args.output.resolve()
    assert dest.is_relative_to(ROOT/"reports")
    assert dest.name.endswith(".tar.gz")
    with tarfile.open(dest,"w:gz",compresslevel=3) as archive:
        for item in included:
            archive.add(item,arcname=item.relative_to(ROOT),recursive=False)
    print("ROUND2_REPORT_ARCHIVE",len(included),dest.stat().st_size,dest,flush=True)
