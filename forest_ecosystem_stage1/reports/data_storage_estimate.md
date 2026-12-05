# 全量存储估算

更新时间：2026-12-05 19:18:15 Asia/Shanghai。候选区域使用检索包络，不等同于最终国界或森林掩膜。

|数据|估算 GiB|依据|精度/限制|
|---|---:|---|---|
|D1|21.56|publisher exact compressed/source sizes|EXACT_FILE_LIST|
|D2|125.25|native 0.1-degree envelope pixels x 14610 days x 7 float32 variables|UNCOMPRESSED_ESTIMATE|
|D3|1378.51|41 actually queried China-envelope MODIS tiles x 828 nominal slots x pilot full-asset mean bytes; one humid-region tile sampled|PLANNING_ESTIMATE_NOT_COMPLETE_MANIFEST|
|D4|242.39|41 actually queried China-envelope MODIS tiles x 828 nominal slots x pilot full-asset mean bytes; one humid-region tile sampled|PLANNING_ESTIMATE_NOT_COMPLETE_MANIFEST|
|D5|33.44|18 x actual 2019 file size; V2.0 other annual assets unresolved|LOW_CONFIDENCE_PROXY|
|D6|7.92|two native uint8 bands x 18 annual slots x envelope MODIS tile count|UNCOMPRESSED_ESTIMATE|
|D7|27.08|actual S3 listing sizes|CANDIDATE_SUM_NOT_FINAL_CHINA_VOLUME|
|D8|7.19|41 actually queried China-envelope MODIS tiles x 242 nominal slots x pilot full-asset mean bytes; one humid-region tile sampled|PLANNING_ESTIMATE_NOT_COMPLETE_MANIFEST|
|D9|2.21|actual HTTP HEAD sizes, missing tile separately recorded|CANDIDATE_SUM_NOT_FINAL_CHINA_VOLUME|
|D10|3.49|publisher exact compressed/source sizes|EXACT_FILE_LIST|

D3/D4/D8 的压缩估算来自实际 COG 总文件大小，具有区域和季节偏差；不是已经下载的体积。精确完整清单未审核前不启动全国 MODIS 下载。原生全部瓦片的未压缩上界见 storage_estimate.csv。

当前 F 盘可用约 3551.29 GiB，最低保留 40 GiB。D1 的 23.15 GB 压缩文件和 D10 的 3.75 GB 满足容量条件；D1 解压 2020 年实际约 0.774 GB，其他年份保持已校验压缩包。CAFA 代表年度约 1.995 GB，未自动获取其他版本或未知体积的整个目录。