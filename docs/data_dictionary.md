# Data contract and provenance

All experiment Parquet/CSV outputs carry data_mode and run_id. Raw downloads have SHA256, URL and actual acquisition time in data/manifests/public_downloads.json. Missing values are NaN/null. Samples use (grid_id, forest_type), never reprojected pixel counts as independent samples.

| Table | Key | Main units/constraints |
|---|---|---|
| samples | sample_id | PF/NF documented codes; map_year<=origin year; forest_fraction>=.20; area_km2 from actual geometry; elevation m; slope degrees; explicit CRS |
| hydro_daily | grid_id,date | sm1/sm2/sm3 m3/m3; root=.07/.21/.72; precipitation mm/day; temperature/dewpoint C; daily approximation VPD kPa; radiation MJ/m2/day |
| hydro_pentad | grid_id,pentad_id | 73/year; actual dates/days; root moisture; 0–100 midrank percentile; complete daily coverage required |
| eco_series | sample_id,slot_id | raw physical EVI/NDVI after one .0001 scaling; true QA-valid area/type area; native slot start/end; 23/year; exact aggregated known weather |
| drought_events | hydro_event_id | grid shared PF/NF exposure; onset, first minimum, end/recovery, pp/pentad rate, pp-days severity, FD/SD, censor cause, group_id |
| baselines | window_id | origin-frozen seasonal values, explicit source-year strings and baseline hash |
| eco_events | eco_event_id | loss_max fraction; loss_cum fraction-days; absolute_loss_cum EVI-days; resistance ratio; recovery/gap interval days; censor reason |
| windows/split_manifest | window_id | target interval contained in split; history/target QA; event/space group; selected/budget_excluded |
| predictions | window_id,model,split,horizon | actual target, actual point, mask, dates, baseline; quantiles only for native Moirai |
| retrieval_audit | query_id,donor_id,mode | all candidates/rejection reasons, distances, selected flag, weights/ESS/support |
| scenario_manifest | scenario_id (supported rows) | original IDs, allowed changes, baseline_id, support/rejection; unsupported rows have no fabricated trajectory |

MODIS SummaryQA==0, DetailedQA bits10/14/15 cleared; raw legal VI range[-2000,10000], fill excluded. QA-valid area fraction>=.60. Marginal QA sensitivity remains P1. Missing QA/target values remain masked, never interpolated from future values.

GEE exports preserve the native climate projection in a sidecar. Pilot polygons must originate from verified actual ERA5-Land grid boundaries. Geodesic areas cannot be assumed equal for all0.1degree cells. The initial GEE categorical mask export is nearest-neighbour on native MODIS support, explicitly labelled; the weighted_pixels implementation accepts exact original-pixel intersection areas. Final boundary-sensitive real cohorts require validated native intersection weights or a declared sensitivity, and cannot be certified merely because the export runs.

Forest map vintage changes, unknown map codes/NoData/CRS and missing source_id are rejected or require separate time-vintage preparation. The initial importer expects already screened stable legal sample IDs; it does not silently carry a later map backwards. A fully time-varying changing-label real cohort remains dependent on original maps and documentation.

Public ORNL test location:26.75N,115.0667E, 1km each side, service9x9 cells and actual available June–September2005 slots. Its collection version is unresolved and land is unclassified; no PF/NF classification or national representativeness is asserted. Isolated QA output is real but is not a complete scientific sample.
