"""Shared input boundary, reproducibility and split definitions."""
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
PROTOCOL = json.loads((ROOT / "protocol.json").read_text(encoding="utf-8"))
SOURCE = Path(os.environ.get(
    "FOREST_STAGE1C_ROOT",
    "/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1",
))
BASE = SOURCE / "data/processed/final_research_dataset_v1"
META = SOURCE / "data/metadata/final_dataset_v1"


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024**2), b""):
            digest.update(block)
    return digest.hexdigest()


def json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def parquet_atomic(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    frame.to_parquet(tmp, compression="zstd", index=False)
    tmp.replace(path)


def require_frozen():
    version = json.loads((META / "dataset_version.json").read_text())
    if (version["status"], version["frozen"], version["final_acceptance_audit_complete"]) != (
        "FINAL_DATASET_READY", True, True
    ):
        raise RuntimeError("Stage 1C frozen acceptance is required")
    for name, key in [("final_acceptance_audit.json", "acceptance_audit_sha256"),
                      ("dataset_checksums.json", "dataset_checksums_sha256")]:
        if sha(META / name) != version[key]:
            raise ValueError(f"Frozen authority checksum disagrees: {name}")
    inventory = json.loads((META / "dataset_checksums.json").read_text())
    hashes = {Path(row["path"]).name: row["sha256"] for row in inventory["metadata"]
              if Path(row["path"]).parent.name == META.name}
    for name in ("spatial_grid_registry.parquet", "forest_group_registry.parquet",
                 "published_partition_inventory.csv", "variable_dictionary.yaml",
                 "research_boundary.yaml", "geographic_reporting_regions.parquet"):
        if sha(META / name) != hashes[name]:
            raise ValueError(f"Frozen registry checksum disagrees: {name}")
    return version


def split_uniform(block, purpose):
    key = f"{PROTOCOL['seed']}:{purpose}:{block}".encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big") / 2**64


def grids(stage):
    grid = pd.read_parquet(META / "spatial_grid_registry.parquet").sort_values("grid_id")
    if len(grid) != 31837 or not grid.grid_id.is_unique:
        raise ValueError("Unexpected frozen grid registry")
    regions = pd.read_parquet(META / "geographic_reporting_regions.parquet",
                              columns=["grid_id", "reporting_region"])
    grid = grid.merge(regions.rename(columns={"reporting_region": "region"}),
                      on="grid_id", validate="one_to_one")
    assert len(grid) == 31837
    for degrees in (2, 4):
        grid[f"block_{degrees}"] = (
            (grid.longitude.round(6) // degrees).astype(int).astype(str) + "_"
            + (grid.latitude.round(6) // degrees).astype(int).astype(str)
        )
    grid["space_reserved"] = grid.block_2.map(lambda x: split_uniform(x, "confirmation") < .20)
    grid["pilot"] = grid.block_2.map(lambda x: split_uniform(x, "pilot") < .10)
    if stage == "all":
        return grid
    return grid.loc[~grid.space_reserved & (grid.pilot if stage == "pilot" else True)].reset_index(drop=True)


def days(values):
    """Integer days since the Unix epoch for inclusive source boundaries."""
    return np.asarray(values, dtype="datetime64[D]").astype("int64")


def date_strings(values):
    return np.asarray(values).astype("datetime64[D]").astype(str)
