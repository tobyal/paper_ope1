from pathlib import Path
import hashlib
import json
import yaml

ROOT = Path(__file__).resolve().parents[2]
STATUSES = {"PASS", "BLOCKED", "FAILED", "NOT_RUN", "NA", "SYNTHETIC_SMOKE", "UNSUPPORTED", "INSUFFICIENT_SUPPORT"}

def digest(value):
    if isinstance(value, Path):
        h = hashlib.sha256()
        with value.open("rb") as f:
            for block in iter(lambda: f.read(2**20), b""):
                h.update(block)
        return h.hexdigest()
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()

def load(path):
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    assert cfg["run"]["data_mode"] in ("real", "synthetic")
    assert not cfg["data"].get("allow_synthetic_fallback_in_real_run", False)
    assert cfg["model"]["prediction_length"] == 12
    return cfg

def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str, allow_nan=False), encoding="utf-8")

class Blocked(RuntimeError):
    pass
