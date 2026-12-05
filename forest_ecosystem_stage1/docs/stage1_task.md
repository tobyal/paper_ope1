# Task: Stage 1 — Forest Ecosystem Data Acquisition

## 1. Project Background

当前仓库目标期刊为 Forest Ecosystems。

母论文：

Understanding flash drought variations in China's
planted and natural forests through machine learning
counterfactual analysis

DOI:
10.1016/j.fecs.2026.100462

本研究关注历史干旱序列与中国人工林、天然林
干旱后生态功能恢复之间的关系。

当前阶段仅进行真实数据获取和数据可行性检查。

禁止开展模型训练、预测任务、干旱事件建模
及生态学结论分析。

## 2. General Requirements

首先检查当前仓库已有目录、代码、数据、
环境配置、可用磁盘空间以及已有下载凭证。

尽可能复用现有代码和数据。

不得覆盖或者删除此前实验产生的数据。
不得使用模拟数据替代真实数据。
不得伪造下载结果。

本阶段研究范围：

Region: China
Historical climate: 1981-2020
Forest identity: 1990-2020
Main ecological observations: 2003-2020
SIF validation: 2018-2020
Target analysis grid: 0.1 degree

当前阶段保留原始产品空间分辨率，
不执行最终空间重采样。

## 3. Dataset Registry

### D1: Annual Planted and Natural Forest Maps

Priority: P0

Source:
https://zenodo.org/records/15559086

API:
https://zenodo.org/api/records/15559086

Required files:
PF_1990.7z through PF_2020.7z

Expected number of files: 31
Expected compressed size: approximately 23.2 GB

Output:
data/raw/forest_type/

Tasks:
1. Query Zenodo metadata.
2. Generate file manifest.
3. Download PF_2020.7z first.
4. Validate MD5 and archive integrity.
5. Inspect archive contents and documentation.
6. Confirm classification codes.
7. If sufficient disk space exists, download all
   required annual archives.

Do not guess planted/natural forest class codes.

### D2: ERA5-Land

Priority: P0

GEE collection:
ECMWF/ERA5_LAND/DAILY_AGGR

Required period:
1981-01-01 to 2020-12-31

Required variables:
- temperature_2m
- dewpoint_temperature_2m
- total_precipitation_sum
- surface_solar_radiation_downwards_sum
- volumetric_soil_water_layer_1
- volumetric_soil_water_layer_2
- volumetric_soil_water_layer_3

Check existing GEE credentials and project settings.

If authorized:
    Download a small real sample first.
    Generate a regional download plan.
    Partition by year or month.

If authorization is unavailable:
    Mark AUTH_REQUIRED.
    Provide precise instructions to the user.
    Continue other datasets.

Output:
data/raw/era5_land/

### D3: MODIS Surface Reflectance

Priority: P0

STAC endpoint:
https://planetarycomputer.microsoft.com/api/stac/v1

Collection:
modis-09A1-061

Platform:
terra

Period:
2003-2020

Required bands:
- Red
- NIR
- Blue
- reflectance quality control
- state quality control
- observation day of year

Discover exact asset keys from metadata.

Do not download unnecessary spectral bands.

Output:
data/raw/modis_evi/

### D4: MODIS GPP

Priority: P0

STAC collection:
modis-17A2HGF-061

Platform:
terra

Period:
2003-2020

Required bands:
- Gpp
- Psn_QC

First query real historical STAC items for
2003, 2010, 2018 and 2020.

Verify actual asset accessibility.
Download a small subset.
Validate raster metadata, scale factors,
units, nodata and quality control.

NASA fallback:
https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/61/MOD17A2HGF/

Use NASA fallback only if credentials exist
and the primary source is unavailable.

Output:
data/raw/modis_gpp/

### D5: Annual Forest Age

Priority: P1

Dataset:
CAFA V2.0

DOI:
10.6084/m9.figshare.24464170

API:
https://api.figshare.com/v2/articles/24464170

Required period:
2003-2020

Retrieve public metadata and actual file list.

Determine:
- filename
- year
- file size
- download URL
- checksum
- archive structure

Download a representative annual file first.

Do not automatically download the complete
archive if its size exceeds the storage budget.

Output:
data/raw/forest_age/

### D6: MODIS Land Cover

Priority: P1

GEE collection:
MODIS/061/MCD12Q1

Period:
2003-2020

Required bands:
- LC_Type1
- QC

Check GEE authentication.

Output:
data/raw/modis_landcover/

### D7: SRTM DEM

Priority: P1

Anonymous object storage:

Bucket:
s3://raster/SRTM_GL1/

Endpoint:
https://opentopography.s3.sdsc.edu

Use anonymous S3 access.

Generate a tile manifest for the China study region.

Download required tiles only.
Do not download the global dataset.

Output:
data/raw/srtm/

### D8: MODIS Burned Area

Priority: P1

STAC collection:
modis-64A1-061

Period:
2000-11 to 2020-12

Required bands:
- Burn_Date
- QA

Use Planetary Computer STAC API.

Output:
data/raw/modis_burned_area/

### D9: Hansen Global Forest Change

Priority: P1

Version:
GFC-2025-v1.13

Official download page:
https://storage.googleapis.com/earthenginepartners-hansen/GFC-2025-v1.13/download.html

Required layers:
- lossyear
- datamask

Download tiles intersecting the China study region.

Preserve raw loss-year values.

Output:
data/raw/hansen/

### D10: TROPOMI SIF

Priority: P2

Source:
https://zenodo.org/records/22766916

API:
https://zenodo.org/api/records/22766916

Required files:

TROPOMI_ANN_dcSIF_0d05deg_8day_2018.nc
TROPOMI_ANN_dcSIF_0d05deg_8day_2019.nc
TROPOMI_ANN_dcSIF_0d05deg_8day_2020.nc

Expected size:
Approximately 3.7 GB.

Validate checksums and NetCDF readability.

Output:
data/raw/tropomi_sif/

## 4. Download Implementation

Create reusable Python download scripts.

Suggested structure:

scripts/data_acquisition/
    download_all.py
    download_zenodo.py
    download_figshare.py
    download_stac.py
    download_gee.py
    download_hansen.py
    download_srtm.py
    verify_downloads.py

configs/
    dataset_registry.yaml
    data_acquisition.yaml

Support the following features:

- Download resume using HTTP Range where supported
- Streaming downloads
- Bounded parallelism
- Retry with exponential backoff
- Checksum validation
- File size verification
- Timeout handling
- Automatic skip of verified existing files
- Temporary .part files
- Atomic rename after successful verification
- Rate limiting
- Structured logs

Do not hardcode credentials or access tokens.
Read existing environment variables or
local credential configurations.

Do not write secrets into logs or manifests.
Do not commit raw data or credentials to Git.

## 5. Download Strategy

Implement two acquisition modes:

Mode A: pilot

Default mode.

For every accessible dataset:
    Query metadata.
    Generate file manifest.
    Download representative real samples.
    Validate downloaded data.

For MODIS:
    Test multiple historical years.
    Inspect exact asset names.
    Use regional COG reads where possible.
    Preserve original quality-control information.

For Zenodo forest maps:
    Download and verify 2020 first.

For SIF:
    Download all three required annual files
    if sufficient disk space exists.

For CAFA:
    Inspect file size before full acquisition.

Mode B: full

Download all required datasets after confirming
the file manifest and storage requirements.

Do not automatically download all global files.

Do not start large nationwide MODIS downloads
without estimating total file size.

If full acquisition is not appropriate,
report the blocker and continue with pilot data.

## 6. Data Validation

For each downloaded dataset, check:

- Actual file format
- File size
- Checksum when available
- Raster or NetCDF readability
- Spatial extent
- CRS
- Spatial resolution
- Temporal coverage
- Band names
- Scale factor
- Offset
- Units
- Nodata
- Quality-control variables
- Product version
- License
- Source citation

For categorical datasets, verify class definitions
from authoritative documentation.

Do not infer category meanings without evidence.

## 7. Dataset Status

Use explicit status values:

NOT_STARTED
METADATA_VERIFIED
MANIFEST_READY
SAMPLE_DOWNLOADED
SAMPLE_VERIFIED
PARTIAL_DOWNLOADED
COMPLETE_VERIFIED
AUTH_REQUIRED
NETWORK_BLOCKED
SOURCE_UNAVAILABLE
STORAGE_BLOCKED
VALIDATION_FAILED

Never report COMPLETE_VERIFIED if only
metadata or sample files have been obtained.

## 8. Required Deliverables

Generate:

reports/data_acquisition_report.md
reports/data_availability.csv
reports/data_storage_estimate.md

data/metadata/dataset_registry.yaml
data/metadata/download_manifest.jsonl
data/metadata/file_inventory.csv

logs/data_acquisition.log

The final report must contain:

1. Existing reusable data in the repository.
2. Available data sources.
3. Successfully downloaded files.
4. Verified temporal coverage.
5. Actual downloaded data volume.
6. Missing datasets and missing years.
7. Authorization requirements.
8. Estimated full acquisition size.
9. Errors and recovery recommendations.
10. Whether D1-D4 are sufficient to start
    the next data processing stage.

## 9. Execution

Do not stop after creating scripts.

Execute the pilot acquisition workflow
and obtain actual data files.

Continue independent downloads if one source fails.

Prioritize D1, D4, D2 and D3.

For sources requiring user authentication,
report the specific manual action required.

Do not introduce additional datasets.
Do not substitute other GPP or climate products
without explicit approval.

Do not perform model training.
Do not generate scientific conclusions.

The primary goal of this stage is to establish
a reproducible and verified real-data foundation.