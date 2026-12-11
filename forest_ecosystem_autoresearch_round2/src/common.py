"""Read-only frozen inputs and atomic Round 2 evidence."""
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs/protocol.yaml"
CFG = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
SOURCE = Path(os.getenv("FOREST_STAGE1C_ROOT", CFG["sources"]["stage1c"]))
PRIOR = Path(os.getenv("FOREST_ROUND1_ROOT", CFG["sources"]["round1"]))
BASE = SOURCE / "data/processed/final_research_dataset_v1"
META = SOURCE / "data/metadata/final_dataset_v1"
DERIVED = ROOT / "data_derived"
EMBARGO = frozenset(range(2015, 2017))
OPENED = tuple(range(2003, 2015)) + tuple(range(2017, 2021))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024**2), b""):
            h.update(block)
    return h.hexdigest()


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def save_json(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(contents, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def parquet_atomic(frame, path):
    if not path.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError(f"Derived data must be written under Round 2: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    frame.to_parquet(tmp, compression="zstd", index=False)
    tmp.replace(path)


def verify_frozen():
    assert ROOT.resolve() not in (SOURCE.resolve(), PRIOR.resolve())
    path = META / "dataset_version.json"
    v = read_json(path)
    assert v["status"] == "FINAL_DATASET_READY"
    assert v["frozen"] is True and v["final_acceptance_audit_complete"] is True
    for name, key in [("final_acceptance_audit.json", "acceptance_audit_sha256"),
                      ("dataset_checksums.json", "dataset_checksums_sha256")]:
        assert sha(META / name) == v[key], name
    checks = read_json(META / "dataset_checksums.json")
    assert checks["final_full_file_rehash_pending"] is False
    assert sha(META / checks["file_inventory"]) == checks["file_inventory_sha256"]
    needed = {"spatial_grid_registry.parquet", "forest_group_registry.parquet",
              "geographic_reporting_regions.parquet", "variable_dictionary.yaml",
              "published_partition_inventory.csv", "research_boundary.yaml"}
    seen = set()
    for record in checks["metadata"]:
        p = SOURCE / record["path"]
        if p.parent == META and p.name in needed:
            assert p.stat().st_size == record["bytes"] and sha(p) == record["sha256"], p
            seen.add(p.name)
    assert seen == needed, needed - seen
    return v


def provenance(sources=()):
    return {"protocol_sha256": sha(CONFIG_PATH), "stage1c_version_sha256": sha(META/"dataset_version.json"),
            "round1_receipt_sha256": sha(PRIOR/"runs/completion_r03/final_receipt.json"),
            "code": {str(Path(p).relative_to(ROOT)): sha(p) for p in sources}, "utc": now()}


def split_registry():
    frozen = pd.read_parquet(META / "spatial_grid_registry.parquet")
    frozen = frozen.sort_values("grid_id")
    assert len(frozen) == 31837 and frozen.grid_id.is_unique
    old = pd.read_parquet(PRIOR / "split_registry.parquet",
        columns=["grid_id", "block_2", "block_4", "region", "space_reserved", "pilot"])
    result = frozen.merge(old, on="grid_id", validate="one_to_one")
    assert len(result) == 31837
    def fold(key):
        h = hashlib.sha256(f"r2-development:{CFG['seed']}:{key}".encode()).digest()
        return int.from_bytes(h[:8], "big") % 3
    result["development_fold"] = result.block_2.map(fold).astype(np.int8)
    result.loc[result.space_reserved, "development_fold"] = -1
    assert result.groupby("block_2").development_fold.nunique().eq(1).all()
    return result.reset_index(drop=True)


def groups(registry):
    g = pd.read_parquet(META / "forest_group_registry.parquet").sort_values("group_index")
    assert len(g) == 47539 and np.array_equal(g.group_index, np.arange(len(g)))
    assert not g.duplicated(["grid_id", "forest_type"]).any()
    return g.merge(registry, on="grid_id", validate="many_to_one")


def ecology_files(year):
    """Hard guard: never return files with embargoed ecological target bytes."""
    if isinstance(year, bool) or int(year) not in OPENED:
        raise PermissionError(f"Ecological target years not available to development: {year}")
    directory = BASE / "ecological_timeseries" / f"year={int(year)}"
    parts = sorted(directory.glob("*.parquet"))
    assert len(parts) == 46 and all(exact_year(p.stem) == int(year) for p in parts)
    return parts


def exact_year(date):
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date)), date
    return int(str(date)[:4])


def day(value):
    return np.asarray(value, dtype="datetime64[D]").astype("int64")


def cvp_year(year):
    years = [x for x in range(1990, 2021, 5) if x < year]
    if not years:
        raise ValueError("No strictly prior CVP map")
    return years[-1]
