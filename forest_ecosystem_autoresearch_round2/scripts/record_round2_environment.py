"""Record version pins from the actual Python environment, without URL metadata."""

import argparse
import importlib.metadata
from pathlib import Path
import platform
import sys

ROOT=Path(__file__).resolve().parents[1]
REQUIREMENTS={
    "model": ("numpy","pandas","PyYAML","pyarrow","scipy","joblib","scikit-learn","xgboost","torch","numba","llvmlite"),
    "data": ("numpy","pandas","PyYAML","pyarrow","scipy","matplotlib","numba","llvmlite"),
}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("environment",choices=REQUIREMENTS)
    args=p.parse_args()
    key=args.environment
    pin=[]
    for name in REQUIREMENTS[key]:
        try:
            pin.append(f"{name}=={importlib.metadata.version(name)}")
        except importlib.metadata.PackageNotFoundError:
            # The module may be unused in the data-only interpreter.
            assert key=="data" and name in {"scipy","numba","llvmlite"}, name
            pin.append(f"# {name} unavailable in this runtime")
    lines=[f"# Python {sys.version.split()[0]}, {platform.system()} {platform.machine()}",
           "# Package versions measured in the server environment."]
    if key=="model":
        import torch
        lines.append(f"# CUDA {torch.version.cuda}, cuDNN {torch.backends.cudnn.version()}")
    (ROOT/"configs"/f"round2_{key}_requirements.lock.txt").write_text(
        "\n".join(lines+pin)+"\n",encoding="utf-8")
