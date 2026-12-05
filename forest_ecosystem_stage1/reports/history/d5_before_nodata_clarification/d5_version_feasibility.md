# D5 V4 候选版本核验

{
  "candidate_status": "SEMANTIC_VALIDATION_PENDING",
  "representative_download_verified": true,
  "same_native_grid_as_v2": false,
  "sample_windows": 0,
  "comparison_scope": "systematic native 64x64 windows; not a full national difference census or ecological analysis",
  "v4_native_metadata": {
    "driver": "GTiff",
    "width": 150000,
    "height": 150000,
    "bands": 1,
    "dtypes": [
      "int16"
    ],
    "crs_wkt": "PROJCS[\"WGS_1984_Albers\",GEOGCS[\"WGS 84\",DATUM[\"WGS_1984\",SPHEROID[\"WGS 84\",6378137,298.257223563,AUTHORITY[\"EPSG\",\"7030\"]],AUTHORITY[\"EPSG\",\"6326\"]],PRIMEM[\"Greenwich\",0],UNIT[\"degree\",0.0174532925199433,AUTHORITY[\"EPSG\",\"9122\"]],AUTHORITY[\"EPSG\",\"4326\"]],PROJECTION[\"Albers_Conic_Equal_Area\"],PARAMETER[\"latitude_of_center\",30],PARAMETER[\"longitude_of_center\",95],PARAMETER[\"standard_parallel_1\",15],PARAMETER[\"standard_parallel_2\",65],PARAMETER[\"false_easting\",0],PARAMETER[\"false_northing\",0],UNIT[\"metre\",1,AUTHORITY[\"EPSG\",\"9001\"]],AXIS[\"Easting\",EAST],AXIS[\"Northing\",NORTH]]",
    "transform": [
      30.0,
      0.0,
      -1800000.0,
      0.0,
      -30.0,
      3150000.0
    ],
    "bounds": [
      -1800000.0,
      -1350000.0,
      2700000.0,
      3150000.0
    ],
    "resolution": [
      30.0,
      30.0
    ],
    "nodata": [
      32767.0
    ],
    "scales": [
      1.0
    ],
    "offsets": [
      0.0
    ],
    "units": [
      null
    ],
    "band_descriptions": [
      null
    ],
    "tags": {
      "AREA_OR_POINT": "Area"
    },
    "sample_unique_raw_values": [
      -1
    ],
    "sample_valid_pixels": 4096,
    "no_resampling": true
  },
  "v2_retained": true,
  "active_version_changed": false,
  "license_status": "NOT_SPECIFIED",
  "temporal_leakage_risk": "Retrospective estimates: author documents bidirectional monitoring, ages before first disturbance, and full Landsat history through 2025; historical values are not guaranteed to use only contemporaneous inputs.",
  "method_change": "V4 improved disturbance detection using optimal topographic correction; cited 2026 method is under review in provider metadata.",
  "annual_download_condition": "Do not acquire all V4 years until formal version-switch decision; verify public annual accessibility separately.",
  "geographic_sample_windows": 220,
  "geographic_comparison_method": "V2 native pixel centers transformed to V4 coordinates; containing V4 native pixel lookup, no bilinear interpolation",
  "v4_annual_files_listed": 18,
  "v4_annual_direct_range_verified": 18,
  "reason": "Representative file verified; changed native extent/origin handled geographically; license unspecified; formal version switch not performed"
}

V2 原始文件保留。年度目录实际探测见 D5_v4_annual_accessibility.csv。空间点位对照仅用于版本质量检查，不是生态变化结果。发布方明确提及双向扰动监测，历史林龄不能假定完全避免未来信息。许可缺失时不擅自沿用 V2 许可；不联系作者，不自动切换或下载所有年度。
