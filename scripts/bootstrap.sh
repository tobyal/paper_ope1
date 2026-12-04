#!/usr/bin/env bash
set -euo pipefail
cd /mnt/sda/ubuntu/lkx/papers/paper_ope1
export http_proxy=http://127.0.0.1:17892 https_proxy=http://127.0.0.1:17892
export HTTP_PROXY=$http_proxy HTTPS_PROXY=$https_proxy
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
mkdir -p reports weights data/manifests data/raw docs/sources
.venv/bin/python -m pip install 'pip==25.0.1' 'setuptools==75.8.0' wheel
.venv/bin/python -m pip install -r requirements-core.txt
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python -m pip freeze > requirements-lock.txt
python3 -m venv .venv_moirai
.venv_moirai/bin/python -m pip install 'torch==2.4.1+cpu' --index-url https://download.pytorch.org/whl/cpu
.venv_moirai/bin/python -m pip install 'uni2ts==2.0.0' 'numpy==1.26.4' 'scipy==1.11.4' 'pandas==2.2.3'
.venv_moirai/bin/python -m pip freeze > requirements-moirai-lock.txt
.venv_moirai/bin/python -c 'from uni2ts.model.moirai import MoiraiForecast,MoiraiModule; import inspect; print(inspect.getfile(MoiraiForecast)); print(inspect.signature(MoiraiForecast.forward)); print(inspect.signature(MoiraiForecast.create_predictor))' > reports/moirai_api.txt
echo PASS > reports/bootstrap.status
