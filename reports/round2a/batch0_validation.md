# Batch 0 validation

PASS_REAL for actual 3-grid/2005 data retrieval and native spatial/QA/unit checks. This is not a drought/recovery scientific result.

| grid_id         | forest_type   |   slots |   evi_valid_slots |   ndvi_valid_slots |   mean_evi_qa_fraction |   mean_ndvi_qa_fraction |   forest_area_m2 | status    |
|:----------------|:--------------|--------:|------------------:|-------------------:|-----------------------:|------------------------:|-----------------:|:----------|
| ERA5_x2781_y651 | NF            |      23 |                 8 |                  8 |               0.440543 |                0.440543 |      7.17437e+07 | PASS_REAL |
| ERA5_x2781_y651 | PF            |      23 |                 7 |                  7 |               0.388434 |                0.388434 |      3.81744e+07 | PASS_REAL |
| ERA5_x2988_y614 | NF            |      23 |                 7 |                  7 |               0.361814 |                0.361814 |      7.29515e+07 | PASS_REAL |
| ERA5_x2988_y614 | PF            |      23 |                 8 |                  8 |               0.397932 |                0.397932 |      3.52872e+07 | PASS_REAL |
| ERA5_x3039_y370 | NF            |      23 |                12 |                 12 |               0.521644 |                0.521644 |      3.61034e+07 | PASS_REAL |
| ERA5_x3039_y370 | PF            |      23 |                13 |                 13 |               0.536468 |                0.536468 |      3.86136e+07 | PASS_REAL |

Raw climate, MODIS GeoTIFFs and DEM tables have recorded hashes. MODIS affine and band order were checked; CVP/optical native polygon area closure passed 1e-4. Exact original forest areas are independent of optical QA. Independent EVI/NDVI masks and DayOfYear summaries are retained.

See batch0_spatial_sensitivity.csv, batch0_native_overlap_audit.json, and the raw/processed example CSVs. Actual EECU remains UNKNOWN; wall time is never substituted. Scaling to Batch 1 requires a separate usage/limited-budget decision.
