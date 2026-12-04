# Round 2A report snapshot

Start with the [execution report](round2a_report.md), [data quality report](data_quality_report.md), [test report](test_report.md), and [acquisition blockers](acquisition_blockers.md).

Batch 0 contains real observations from three ERA5-Land grids in 2005: 1,095 daily climate records and 138 forest/composite rows. The primary 60% valid-area QA threshold retains 55 vegetation rows. The final server compatibility suite passed 90 tests. These establish data-pipeline and engineering evidence; the multi-year Micro-pilot and ecological event experiments remain incomplete. Actual EECU usage is UNKNOWN.

The publication includes reports, analysis tables, provenance manifests, and execution logs. Code changes referenced by these reports are identified in [source_hashes.json](source_hashes.json) and remain in the existing project workspaces; this report-only commit does not publish that source revision. Original CVP archives, raster data, model weights, and OAuth credentials are outside this report snapshot. The source description document is summarized by [cvp_classification_audit.md](cvp_classification_audit.md) and [cvp_codes.json](cvp_codes.json).

The historical reports retain the state at experiment completion, including the statement that no automatic push had occurred. This later report publication follows the user's explicit Git request. `BLOCKED`, `NOT_RUN`, and typed experiment-status rows are execution states, not fabricated observations or zero-valued ecological results.

Useful entry points:

- [Batch 0 validation](batch0_validation.md) and [GEE usage ledger](gee_usage_report.csv)
- [QA threshold sensitivity](qa_threshold_summary.csv) and [spatial sensitivity](spatial_sensitivity_summary.csv)
- [Experiment status](experiment_status.csv) and [stage gates](gate_status.csv)
- [Code fixes](code_fix_report.md) and [execution environment](execution_environment.md)
- [Finite extension plan](micro_plan.json) and [Round 2B readiness](round2b_readiness.md)
