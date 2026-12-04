# Real data acquisition blockers

Complete real research samples: **0**. No synthetic fallback is allowed.

## CVP: BLOCKED

- Official source: https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a
- Expected path: `data/raw/CVP/China_Forest_Planted_Natural_Map_1990_2020.zip`
- Product: v1 1990-2020; fields: PF/NF labels; units: category.
- Evidence: CVP raster and documented category codes unavailable; public API file list empty.

## ERA5_LAND: BLOCKED

- Official source: https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR
- Expected path: `data/raw/ERA5_LAND/`
- Product: GEE DAILY_AGGR; fields: sm1 sm2 sm3 precipitation T Tdew; units: m3/m3; m/day; K.
- Evidence: GEE/CDS credentials and project absent; no 1981-2020 grid daily data.

## MOD13Q1_061: BLOCKED

- Official source: https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD13Q1
- Expected path: `data/raw/MOD13Q1_061/`
- Product: 061; fields: EVI NDVI SummaryQA DetailedQA DayOfYear; units: scaled EVI.
- Evidence: No verified 061, PF/NF-resolved 2001-2020 samples. Public ORNL subset version unresolved.

## SRTM: BLOCKED

- Official source: https://developers.google.com/earth-engine/datasets/catalog/USGS_SRTMGL1_003
- Expected path: `data/raw/SRTM/`
- Product: 003; fields: elevation slope; units: m; degrees.
- Evidence: No authenticated GEE or provided raster.

## ORNL_MOD13Q1_PARTIAL: PASS

- Official source: https://modisrest.ornl.gov/rst/api/v1/MOD13Q1/subset?latitude=26.75&longitude=115.0667&startDate=A2005161&endDate=A2005273&kmAboveBelow=1&kmLeftRight=1
- Expected path: `data/raw/MOD13Q1_partial/subset_2005.json`
- Product: unresolved; not assumed 061; fields: all published subset bands; units: raw int with catalogue scale.
- Evidence: QA-only public partial data; no PF/NF labels; never enters main real pipeline

## Minimum next commands

```bash
# After local browser authorization, without sharing secrets in chat:
.venv/bin/pip install earthengine-api
.venv/bin/earthengine authenticate
.venv/bin/python scripts/export_gee.py --project YOUR_EXISTING_PROJECT --grid-file data/raw/pilot_grids.geojson --year 1981 --kind climate --dry-run
# CVP: download the archive AND cvp_pnfm_description_doc.zip using the official portal,
# place under data/raw/CVP/, record actual category values in data/raw/cvp_codes.json.
.venv/bin/python scripts/prepare_real.py --help
.venv/bin/python -m ecofm.cli run --config configs/real_pilot.yaml --resume
```

No GEE task is submitted without an explicit --submit. ORNL subset has no forest-origin labels and unresolved collection version; it is isolated in MOD13Q1_partial. Zenodo alternative metadata was inspected (23.2 GB national archives); no automatic product substitution or full-country download.
