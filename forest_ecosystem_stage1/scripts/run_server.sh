#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export FOREST_RUNTIME_CONFIG="$project_dir/configs/server_runtime.yaml"
export FOREST_PATH_MAP="$project_dir/configs/server_path_map.json"
# Google clients use the verified server reverse forward. Acquisition requests
# independently select a direct route for providers that passed direct tests.
export HTTPS_PROXY=http://127.0.0.1:17892 HTTP_PROXY=http://127.0.0.1:17892
export FOREST_COG_PROXY="${FOREST_COG_PROXY:-http://127.0.0.1:17892}"
export https_proxy="$HTTPS_PROXY" http_proxy="$HTTP_PROXY"
unset ALL_PROXY all_proxy
export NO_PROXY=localhost,127.0.0.1,::1 no_proxy=localhost,127.0.0.1,::1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 GDAL_NUM_THREADS=1
cd "$project_dir"
exec "$project_dir/../.venv_stage1c_py312/bin/python" "$@"
