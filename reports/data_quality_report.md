# Data quality and cohort flow

## Actual real public partial data

{
  "status": "PASS",
  "dates": 8,
  "pixel_observations": 648,
  "unique_service_cells": 81,
  "accepted_pixel_observations": 206,
  "complete_research_samples": 0,
  "scientific_use": "none; version and forest-origin unresolved"
}

No PF/NF origin label, verified .061 collection or 1981–2020 climate. Complete main-study real samples=0.

| date | raw_pixels | valid_pixels | valid_fraction | mean_evi_QA_valid | source_id | data_mode | forest_type | product_version | status | scope |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2005-06-10 | 81 | 81 | 1 | 0.473925 | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |
| 2005-06-26 | 81 | 16 | 0.197531 | 0.431225 | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |
| 2005-07-12 | 81 | 0 | 0 | NA | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |
| 2005-07-28 | 81 | 0 | 0 | NA | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |
| 2005-08-13 | 81 | 0 | 0 | NA | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |
| 2005-08-29 | 81 | 0 | 0 | NA | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |
| 2005-09-14 | 81 | 81 | 1 | 0.436686 | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |
| 2005-09-30 | 81 | 28 | 0.345679 | 0.431489 | ORNL_MOD13Q1_PARTIAL | real | UNCLASSIFIED | UNRESOLVED | PASS | QA_ONLY |

## Synthetic engineering cohort

{
  "grids": 12,
  "forest_samples": 24,
  "daily_rows": 175320,
  "eco_slots": 11040,
  "first_date": "1981-01-01 00:00:00",
  "last_date": "2020-12-31 00:00:00"
}

{
  "insufficient_common_history_or_horizon": 20,
  "target_crosses_split": 30
}

| forest_type | fd_sd | events | cumulative_coverage | recovered | no_loss | censored_or_uncertain |
| --- | --- | --- | --- | --- | --- | --- |
| NF | FD | 98 | 0.387755 | 0.306122 | 0.397959 | 0.295918 |
| NF | SD | 54 | 0.111111 | 0.277778 | 0.685185 | 0.037037 |
| PF | FD | 98 | 0.438776 | 0.265306 | 0.428571 | 0.306122 |
| PF | SD | 54 | 0.166667 | 0.333333 | 0.648148 | 0.0185185 |

Synthetic values are not evidence about forests. QA/area thresholds and actual days are not relaxed to manufacture support.
