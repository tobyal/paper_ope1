# Stage 1C server operations

Primary project: `/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1`.

Python: `../.venv_stage1c_py312/bin/python` (3.12.16). Use `bash scripts/run_server.sh ...` to apply the verified server runtime/path mapping. Existing Stage 1B source/processing identities remain preserved. No local Windows acquisition worker owns the national state.

The server loopback proxy at `127.0.0.1:17892` is an inspected SSH reverse forward to the local proxy. Google access depends on this connection. The later production Range comparison supersedes the initial small-window route benchmark: COG now prefers direct server access, retaining the verified forward only as a bounded fallback. SRTM retains its measured route. This is not an independent server proxy service. Never log a signed URL, credential, token, or OAuth response.

## Current processing

- `stage1c_adaptive_production.py climate`: disjoint native spatial-block owners run `stage1c_climate.py`, with one shared GEE concurrency/rate controller. Original variables, derivatives, pentads and checkpoint identities are retained.
- `stage1c_adaptive_runtime.py modis`: eight isolated tile workers, one COG handle per asset and disjoint native windows, unchanged strict QA and scientific accumulators. All HTTP bridges share PC concurrency/rate control and a private in-memory SAS broker.
- `stage1c_adaptive_runtime.py fire|landcover`: monthly D8 and annual D6 run independently. D6 no longer waits for all climate years; it shares the global GEE limiter.
- `stage1c_static_sources.py`: required source files only, partial-byte resume, publisher checksum where supplied plus SHA-256. Finish existing partial files, then forest-loss files, then remaining terrain files.
- `stage1c_adaptive_runtime.py static D7|D9`: original verified static scientific functions use shared CPU slots, initialized from half the measured available capacity and capped at 80%. D7 requires verified required halo neighbours. Native boundary support remains in CVP CRS with the original geometry/convergence gates.
- `stage1c_sif.py`: 123 observed dates completed from three preserved NetCDFs; coarse observations remain shared and year-end source support uncertainty remains explicit.

All drivers use separate writer locks and atomic publication. Before changing implementation, stop only the owned worker tree at retained checkpoints, archive the earlier code, validate compatibility, then restart. Do not run a second writer against the same state directory. A progress file is not an acceptance certificate.

## Evidence and inspection

`scripts/stage1c_progress_report.py` writes the current physical partition inventory and PARTIAL reports. `scripts/stage1c_quality_audit.py` validates actual published values and keys, creates per-grid/year coverage, and distinguishes unprocessed, source missing, QA rejected, and inadequate valid area. These interim scripts never promote the dataset to READY.

`scripts/data_acquisition/final_dataset.py` supplies bounded table iteration, strict historical-identity checks, annual attribute joins and interval links. Default scientific access rejects an unfinished/unfrozen dataset. The forest-grid physical files retain excluded candidates for audit; the logical reader filters to the frozen acquisition registry.

Use `scripts/server_gee_usage.py` for a read-only monitoring attempt. Data authorization works, while Cloud Monitoring returns insufficient scopes. The user subsequently confirmed remaining monthly compute and authorized bounded national GPP repair. Monitoring-only 403 does not block data access. Numeric EECU usage remains unknown; never infer it from elapsed time, bytes, or successful downloads. Use existing credentials without reauthentication when real initialization/read/download tests pass. All Google Cloud Console links must include `authuser=1`.

`stage1c_gpp_dynamic_queue.py` uses `stage1c_gpp_repair_source.py` to export the complete 2014 MOD17A2HGF.061 calendar uniformly. Its 8 processes and at most 16 outstanding jobs replace the imbalanced fixed shards, sharing the global adaptive GEE limit. It uses at most 15 dates per new int32 native request (<32 MiB) and preserves all earlier verified batches. `stage1c_gpp_repair_aggregate.py` combines original EVI with actual GEE GPP footprints and verified conservative common footprint intersections. Source batch equivalence to NASA HDF remains unverified; no QA relaxation is allowed.

`data/metadata/performance/control.json` contains operational limits and the user's 3.33% used / 96.67% remaining monthly reading. `stage1c_adaptive_controller.py` evaluates real requests/resources every five minutes. `stage1c_throttle.py` uses process-wide file locks and append-only per-process request logs; old SQLite telemetry remains evidence only. The SAS broker stores ephemeral signatures only in memory, serves a user-private Unix socket, and renews only at actual expiry or after actual 403. Start it before native COG workers.

`stage1c_guarded_pipeline.py landcover` resumes transient network failures at most three times, retaining verified annual and block receipts. Unknown failures, integrity errors, actual quota errors and authorization failures require inspection. A broken pool is not assumed to be an out-of-memory event: inspect its initializer traceback. Existing legal Google credentials are refreshed in bounded attempts and reused in process memory; this is not a new user authorization.

For inspection, run `stage1c_performance_report.py`, `stage1c_gpp_repair_status.py`, and the existing progress/quality scripts. Performance comparisons use unfinished real production work and report different batch composition and outages explicitly; they never infer EECU usage from bytes or elapsed time.

The project budget is 250 GiB including the retained local snapshot and temporary reserve; preserve at least 40 GiB free. No old raw data may be deleted. No scientific hypothesis tests or training may start before final acceptance.
