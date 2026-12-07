# Stage 1C 全国数据可用性验收审核

审核时间 UTC：2026-12-07T06:08:11.708467+00:00。

可用性审核：PASS；正式冻结仍须最终程序通过全部完整性及来源冻结检查。仅使用数据可用性、时间支持、森林身份和 QA 字段，没有开展科学实验，没有修改研究范围、数据或 QA。

## 审核结论与依据

- Complete production and QA evidence: 6,925 partitions, 828 ecological dates, 242 fire months, 46 repaired 2014 GPP dates; all 465,138,570 climate grid-days and 39,362,292 ecological group-periods processed. No unprocessed observations remain.

- Availability was reviewed beyond the automatic >=1-observation screen. Across all 18 years, >=12 joint sufficient-area periods plus complete 1981-2020 climate exist for 19,280-24,249 natural and 8,310-13,332 planted distinct grids per year. All metrics retain original native QA and >=0.5 valid forest-area threshold.

- Temporal support is substantial but incomplete: 14,914 natural and 5,946 planted grids have >=12 joint valid periods in each of all 18 years; 21,993 and 10,823 respectively have this support in at least 10 years. Twelve periods is descriptive, not a post hoc scientific inclusion rule.

- Geographic coverage is not confined to one site: annual >=12-joint-period grids occupy 507-545 natural and 409-454 planted fixed 1-degree blocks. Six of seven fixed reporting regions retain both types with >=12 joint periods and complete climate in every year (minimum among these regions/types/years is 518 distinct grids). Northwest planted coverage remains limited and is not certified for a regional two-type comparison.

- Long gaps and systematic missingness were explicitly reviewed rather than hidden by calendar completion. All observations and forest groups are retained. D6/D7/D9 are spatially aligned with strong coverage; D8 missing observed area is explicit; D10 support restrictions and D5 non-adoption are documented.

- On this evidence the national data asset has an adequate multi-year, multi-region observed basis to freeze after the remaining integrity/provenance gates. This is data-readiness assessment only; no event selection, ecological effect analysis, hypothesis test or statistical power claim was performed.

## 必须保留的限制

- QA-sufficient joint observations comprise only 35.48%-44.52% of eligible natural and 33.90%-46.07% of eligible planted annual periods. Annual medians are 17-21 and 15-22 periods out of 46. This does not establish adequate observations around any specific drought/recovery event.

- Among groups eligible at least once during 2003-2020, 138 natural and 68 planted grids never have a >=0.5-area joint observation. Maximum below-half-area missing runs reach all 828 periods; 1,223 natural and 464 planted groups have at least one run >=46 periods. No imputation or deletion was used.

- For below-half-area joint support, per-grid maximum missing-run medians are 21 natural and 19 planted periods; 90th percentiles are 32 and 30. Runs break when historical forest identity is ineligible. Acquisition-calendar run lengths do not prove uninterrupted source support or justify filling gaps.

- Northwest planted coverage is 6-53 distinct grids per year, including the >=12-period count. All 54 original <100 warnings (18 years x 3 metrics) remain. The 100-grid reference and 12/23-period summaries are not significance/power guarantees, and distinct grids are not assumed statistically independent.

- The South reporting region may have only 20 natural and 19 planted grids with >=23 joint periods in its sparsest years. Dense year-round or recovery-window support must be checked prospectively at the event level before scientific use; this review does not approve those future sample rules.

- Forty-nine of 31,837 acquisition grids have no day with all seven original climate fields, producing 715,890 incomplete climate grid-days; retain them explicitly. The remaining 31,788 grids have complete seven-field 1981-2020 support. Retained negative VPD approximations and original-field limitations remain documented.

- Fire observation coverage varies: monthly area fractions reach minima 0.570364 natural and 0.376407 planted; absent fire observation cannot be interpreted as zero burned area.

- Fixed coordinate reporting regions and 1-degree blocks are not verified reproductions of the mother paper climate zones. Preserve the frozen national domain; do not infer climate-zone comparison readiness from these counts.

- CVP five-year identity and nominal datum transformation, 2014 GPP distributor differences with NASA HDF authentication/batch verification unresolved, SIF coarse mixed footprint and unresolved final 2020 source end bound, and D5 V4 license-driven NOT_ADOPTED all remain in force.

- Assessment PASS is not FINAL_DATASET_READY. The finalizer must still verify complete file integrity, freeze source/code/configuration evidence, and write canonical frozen=true only after every remaining gate passes.

## 可追溯证据

完整审核绑定 `data/metadata/final_dataset_v1/data_availability_assessment.json`。逐年逐区域时间覆盖见 `availability_review_region_temporal_support.csv`，空间块覆盖见 `availability_review_spatial_block_support.csv`，完整缺测与纵向计数见 `data_availability_review_metrics.json`。审核绑定五份原始覆盖文件的 SHA-256，并另行绑定全部补充证据；不会将未审核的新版本自动视为通过。
