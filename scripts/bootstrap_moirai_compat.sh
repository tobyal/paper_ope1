#!/usr/bin/env bash
set -euo pipefail
cd /mnt/sda/ubuntu/lkx/papers/paper_ope1
export http_proxy=http://127.0.0.1:17892 https_proxy=http://127.0.0.1:17892
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4
# Official torch<2.5 CPU index failed with TLS EOF; preserve evidence and test
# the available torch 2.8 API explicitly. This is a declared compatibility experiment.
python3 -m venv --system-site-packages .venv_moirai
.venv_moirai/bin/python -m pip install --no-deps 'uni2ts==2.0.0'
.venv_moirai/bin/python -m pip install 'numpy==1.26.4' 'scipy==1.11.4' 'pandas==2.1.4' 'gluonts==0.14.4' 'lightning==2.5.0.post0' 'einops==0.7.0' 'jaxtyping==0.2.38' 'hydra-core==1.3.2' 'python-dotenv==1.0.0' orjson tensorboard multiprocess safetensors huggingface_hub 'datasets==2.17.1' 'jax==0.4.30' 'jaxlib==0.4.30' decorator
.venv_moirai/bin/python -m pip freeze > requirements-moirai-lock.txt
.venv_moirai/bin/python -c 'from uni2ts.model.moirai import MoiraiForecast,MoiraiModule; import inspect; print(inspect.getfile(MoiraiForecast)); print(inspect.signature(MoiraiForecast.forward)); print(inspect.signature(MoiraiForecast.create_predictor)); print(inspect.getsource(MoiraiForecast.describe_inputs))' > reports/moirai_api.txt
echo PASS_COMPATIBILITY_IMPORT > reports/bootstrap_moirai.status
