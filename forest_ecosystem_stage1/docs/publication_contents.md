# Stage 1B Revised Git publication

This directory publishes the existing Stage 1 project plus the completed Stage 1B Revised code, configuration, tests, data inventories, source catalogues, processing provenance, reports, figures, and execution logs.

The authoritative pilot outcome is [stage1b_revised_report.md](../reports/stage1b_revised_report.md). It covers two regions and 50 ERA5-Land grids. The persisted test evidence records 38 passing tests. Complete processing calendars do not imply that every date has valid observations; retain the documented 2014 GPP quality gap and sparse northeast planted-forest support.

The publication excludes raw raster/NetCDF/archive files, structured research partitions, spatial Parquet tables, SQLite checkpoints, temporary caches, virtual environments, source paper copies, credentials, keys, and signed access tokens. Existing local scientific data are not moved or deleted. `data/raw` is a local junction and is never traversed by the publisher. Earlier repository history is preserved.

`reports/stage1b_git_publication_manifest.json` lists the selected files with exact SHA-256 hashes and records the exclusion and credential-scan results. It excludes itself from its file inventory. `.gitattributes` disables newline conversion in this project so scientific source fingerprints and published evidence remain byte-identical to the audited local files.

The full source catalogues and JSONL manifests are metadata, not image or research-array payloads. Historical metadata remain historical evidence; active data identities and current processing results are identified by the revised report and current registry. Local absolute paths in audit records identify the original execution environment and do not imply that those files are included in Git.

To repeat the complete acceptance suite, restore the separately held scientific data and checkpoints and use the documented Python environment. A fresh Git checkout alone does not contain those data or GEE authorization. See [stage1b_streaming_operations.md](stage1b_streaming_operations.md) for execution and recovery details. No national acquisition is triggered by publication.
