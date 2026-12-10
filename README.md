# paper_ope1：森林生态 AutoResearch

已完成基于 Stage 1C v1 冻结数据的全国水文暴露分析、生态配对探索、独立时空确认和自主敏感性实验。GPP 差异保留为候选，独立确认未达到预登记标准。

- [AutoResearch 项目入口](forest_ecosystem_autoresearch/README.md)
- [最终研究报告](forest_ecosystem_autoresearch/runs/completion_r03/reports/autoresearch_report.md)
- [论文依据与实验取舍](forest_ecosystem_autoresearch/runs/extension_r04/reports/literature_to_experiment.md)
- [Stage 1C 冻结数据交付](forest_ecosystem_stage1/README.md)

以下为已完成的数据建设及既往研究阶段记录。

---

# paper_ope1 — 当前成果：Stage 1C 全国森林生态数据集

Stage 1C 已于 **2026-12-07 14:56（北京时间）**完成最终验收并冻结：`FINAL_DATASET_READY`。本阶段完成真实数据建设与质量验收，未开展新的模型训练或生态科学实验。

- [Stage 1C 项目入口](forest_ecosystem_stage1/README.md)
- [最终报告](forest_ecosystem_stage1/reports/stage1c_final_report.md)与[数据质量报告](forest_ecosystem_stage1/reports/final_data_quality_report.md)
- [Git 发布范围与服务器数据位置](forest_ecosystem_stage1/docs/stage1c_repository_publication.md)

Git 保存代码、报告及精简清单；原始数据、研究数据表、认证文件和运行缓存保留在 Git 之外。以下 Round 1 内容为此前独立研究阶段的历史记录，其样本数及阻塞状态不代表 Stage 1C 当前状态。

---

# EcoFM-RAG-CF — Round 1

## Executed results

Read the [final report](round1_report.md) and [repository evidence index](docs/repository_contents.md).
The actual run passed **63 tests** and used the real pretrained Moirai checkpoint on synthetic engineering data.
Complete real research samples remain **0**: G0 passed; real G1–G6 remain blocked.
Synthetic results establish no forest ecological conclusion. Model comparisons, negative results, rejected scenarios, data blockers and execution logs are included.

This Git snapshot omits intermediate pickle caches and model weights. **Run a fresh clone without `--resume`** on its first execution; the complete existing server workspace supports resume.

Remote execution root: `/mnt/sda/ubuntu/lkx/papers/paper_ope1` on `ubuntuA6000`.
Local source/delivery root: `E:/codex_projects/paper_ope1/EcoFM-RAG-CF`.
The full task contract is preserved in `EcoFM_RAG_CF_Round1_Codex_Prompt.md`.

This is retrospective conditional EVI hindcasting with given weather/water trajectories.
Future EVI, NDVI, QA and ecological response labels never enter model inputs or retrieval keys.
Synthetic and real modes are physically separated. A successful smoke run provides no forest ecological evidence.

## Installation and commands

The existing server CUDA PyTorch is reused in `.venv`; project dependencies are installed in the project environment.
The official Uni2TS adapter uses `.venv_moirai` and a local revision-pinned checkpoint.
Both actual dependency locks and installation failure/retry logs are retained.

```bash
cd /mnt/sda/ubuntu/lkx/papers/paper_ope1
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements-core.txt
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
export CUDA_VISIBLE_DEVICES=2 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
.venv/bin/python -m ecofm.cli preflight --config configs/real_pilot.yaml
.venv/bin/python -m ecofm.cli run --config configs/smoke.yaml
.venv/bin/python -m ecofm.cli run --config configs/real_pilot.yaml
.venv/bin/python -m pytest -q --junitxml=reports/pytest_results.xml
```

CPU mode: set `run.device: cpu` and `CUDA_VISIBLE_DEVICES=`. Moirai is a separate subprocess and respects CUDA_VISIBLE_DEVICES.
Bootstrap attempts with official torch 2.4.1 CPU wheels failed with TLS EOF. The actual working import/inference environment is recorded separately; Uni2TS with torch 2.8 is an explicit compatibility exception, not upstream support.

All CLI stages are executable: `preflight acquire prepare events split fit retrieve scenario evaluate run report`.
A requested stage automatically restores or builds its prerequisites. Cache keys include code, configuration, real input hashes and checkpoint revision. A failed stage is retried; successful stages with the same key are restored. A changed protocol creates a different run directory, retaining prior evidence. Exit code 2 indicates a recorded blocker/failure, not success.

## Data import and authentication

The required input contract is `data/processed/real/{samples,hydro_daily,eco_series}.parquet`.
Use `scripts/prepare_real.py --help` to import actual pilot exports, preserving true areas and source metadata. Source CSVs and original rasters are not overwritten. Verified product collection, CVP documentation hash and grid projection are mandatory.

```bash
.venv/bin/pip install earthengine-api
.venv/bin/earthengine authenticate
.venv/bin/python scripts/export_gee.py --project YOUR_EXISTING_PROJECT \
  --grid-file data/raw/pilot_grids.geojson --year 1981 --kind climate --dry-run
```

Use the existing user's GEE project. Add `--submit` only to the reviewed, bounded one-year pilot export. The dry run never creates a task. For MODIS, also provide `--cvp-asset`, `--cvp-codes data/raw/cvp_codes.json` and a legal `--map-year`. Category codes are never guessed. Export masks use nearest categorical sampling at the MODIS support; final boundary-sensitive cohorts require native-area overlap sensitivity, described in the data dictionary.

CVP: download the actual `China_Forest_Planted_Natural_Map_1990_2020.zip` and `cvp_pnfm_description_doc.zip` through the [official NESDC portal](https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a), place them in `data/raw/CVP/`, then record documented PF/NF values and metadata in `data/raw/cvp_codes.json`.
CDS alternative: configure your own `~/.cdsapirc` via the [official CDS setup](https://cds.climate.copernicus.eu/how-to-api), accept the dataset terms and download the pilot region. Earthdata alternative: authorize via [NASA Earthdata](https://urs.earthdata.nasa.gov/), retain credentials outside this project. Do not put tokens in code or chat.

Current public ORNL MODIS pixels are **unclassified, collection version unresolved**, stored in `data/raw/MOD13Q1_partial`. They are QA-only and never silently replace MOD13Q1.061 or forest-origin labels.
No real sample is synthesized when credentials/files are missing. Exact blockers, expected fields and minimum paths are in `reports/data_acquisition_blockers.md`.

## Code mapping and outputs

| Contract modules | Implementation |
|---|---|
| Data catalog/download/schema/QA/temporal/spatial | `acquisition.py`, `data.py`, `scripts/acquire_public.py`, `export_gee.py`, `prepare_real.py` |
| Drought/baseline/response/history | `ecology.py` |
| T/S/groups/audit/windows | `windows.py` |
| Seasonal/XGBoost/Bi-GRU/Moirai | `models.py`, `scripts/moirai_worker.py` |
| Library/distance/filter/fusion | `retrieval.py` |
| Matching/coherent blocks/joint support/CF0/1/2/4 | `scenarios.py`, `Pipeline.do_scenario` |
| Paired observations/regression/uncertainty | `analysis.py` |
| Evaluation/matrix/history/robustness/report | `evaluation.py`, `pipeline.py`, `reporting.py` |

Every run lives under `artifacts/<real|synthetic>/<run_id>/`. Current pointers are `reports/latest_synthetic.txt` and `reports/latest_real.txt`.
Full models, actual predictions, accepted/rejected retrieval candidates, scenario manifests, tables, raw logs and checksums are retained. Status matrices for blocked real experiments contain no invented measurements. Missing genuine Parquet outputs are explicitly listed in the manifest instead of filled with fake rows.

Delivery report: `round1_report.md`; per-mode reports: `reports/round1_report_synthetic.md`, `reports/round1_report_real.md`.
Read `docs/assumptions.md` before interpreting any table. P1/P2 are not promoted merely because smoke succeeds.
