# Scenario interpretation and support

CF0 leaves all values unchanged and repeats the same prediction batch with the same RNG seed. Observations remain a separate factual response.
CF1 replaces the entire given future weather/water block from a legal historical donor, preserving the anchor history and static environment. It compares joint disturbance trajectories rather than an isolated speed intervention.
CF2 replaces historical EVI/NDVI masks, meteorology and water together; origin-past summaries are recomputed from the audited donor history. The current future exposure and anchor evaluation baseline stay fixed.
CF4 crosses two coherent history blocks with fast/slow disturbance blocks; the four-way response contrast is calculated only if every combination passes support. The fixed H cumulative-loss endpoint is primary; missing recovery is not assigned H.

Matching uses train-only earlier events, identical forest type/climate/season/grid, minimum percentile within5pp, duration within10days and elevation within300m. CF1 additionally checks history anomaly within0.1. High/Normal history strata use train75th and25th–75th percentiles, at least8 records per stratum. These strict choices deliberately permit UNSUPPORTED results.

The conservative same-grid rule preserves the original percentile reference. VPD, precipitation and raw soil summaries remain from the same audited joint source block rather than independently manipulated columns. No new atmospheric trajectory is generated. A transplant needing different composite lengths or cross-grid percentile recalculation is rejected. The source pentad trajectory is rerun through the event detector. Without observed support, no ecologically interpretable effect is emitted.

For Moirai, implemented sensitivity compares pure FM, fixed supported prediction donors, re-retrieved donors, and exclusion of construction donors. No probabilistic calibration of blended outputs is claimed. Fixed model seeds and batch ordering are recorded; sampling variability is not presented as causal uncertainty.
