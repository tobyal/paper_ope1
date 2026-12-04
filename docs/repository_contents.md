# Git repository contents and experiment evidence

This repository contains the executed Round 1 implementation and a selected snapshot of the final experimental evidence. **No real forest ecological conclusion was established.** All numerical model comparisons use explicitly labelled synthetic engineering data. The real-data run records blockers and the isolated public MODIS QA check.

## Start here

- [Final Round 1 report](../round1_report.md)
- [Data quality](../reports/data_quality_report.md), [data acquisition blockers](../reports/data_acquisition_blockers.md), and [P0 execution matrix](../reports/p0_compliance.csv)
- [Model comparison](../reports/synthetic_model_metrics.csv), [ablations](../reports/synthetic_ablation_metrics.csv), and [history-length comparison](../reports/synthetic_history_length_metrics.csv)
- [Scientific analysis results and statuses](../reports/synthetic_science_results.csv), [scenario results](../reports/synthetic_counterfactual_results.csv), and [robustness](../reports/synthetic_robustness.csv)
- [Test report](../reports/test_report.md), [actual execution log](../reports/round1_final_execution.log), and [JUnit results](../reports/pytest_results.xml)
- [Static-channel audit](../reports/static_information_audit.json), [equal-information controls](../reports/static_fairness_metrics.csv), and [stratified retrieval coverage](../reports/support_coverage_by_stratum.csv)

## Included run snapshots

| Run | Scope |
| --- | --- |
| `artifacts/synthetic/round1_smoke_seed42_27b93caf/` | Manifest, resolved configuration, generated synthetic data, predictions, tables, retrieval and scenario audits, logs, and model inference evidence |
| `artifacts/real/round1_real_pilot_seed42_59d75b2c/` | Manifest, resolved configuration, public partial QA observations, source and quality records, blocked-result tables, report, and log |
| `artifacts/synthetic/static_information_audit_df8c4dc2fc/` | Independent audit manifest, predictions, comparison table, and Moirai perturbation inference evidence |

`reports/repository_snapshot.json` lists the selected files and their SHA-256 values. The original experimental manifests are preserved verbatim, including references to files retained only on the execution server. Those references do not mean that every original run file is in Git.

## Retained on the execution server

Virtual environments, official model weights, trained checkpoints, Python pickle caches, downloaded source PDFs, raw download caches, earlier trial directories, and the complete delivery archive are outside this Git snapshot. Final analytical Parquet/CSV/NPZ outputs are included. Failed-attempt logs in `reports/` are retained to preserve the execution history.

The complete working directory is `/mnt/sda/ubuntu/lkx/papers/paper_ope1` on `ubuntuA6000`. The original complete delivery archive is `/mnt/sda/ubuntu/lkx/papers/paper_ope1_round1_delivery.tar.gz`; it predates the Git publication documentation. Trained checkpoint hashes and official checkpoint provenance remain available in the included manifests and reports.

## Re-running a fresh clone

Follow the installation and model-download instructions in [README](../README.md), `scripts/bootstrap.sh`, `scripts/bootstrap_moirai_compat.sh`, and `scripts/acquire_public.py`. The Moirai adapter requires the real official checkpoint and its separate environment. The recorded torch 2.8 / Uni2TS compatibility exception still applies.

For the **first execution in a fresh clone**, run without `--resume`, because this repository deliberately omits intermediate pickle caches:

```bash
CUDA_VISIBLE_DEVICES=2 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4 \
  .venv/bin/python -m ecofm.cli run --config configs/smoke.yaml
```

Use `--resume` only after the local execution has created its caches, or in the existing complete server workspace. The saved experiment tables can be inspected directly without installing the model environment. Real-data execution remains blocked until verified CVP and matching climate/remote-sensing inputs are available.
