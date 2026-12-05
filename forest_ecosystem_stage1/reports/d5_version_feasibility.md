# D5 V4.0 候选版本可行性

状态：SEMANTIC_VALIDATION_PENDING。V2.0 保持 active，两个版本没有混用。

- V4 的 2019 ZIP 已完成发布方 MD5、ZIP CRC 和原生栅格校验。
- 2003–2020 的 18 个年度文件均通过真实 HTTP 206 / TIFF 文件头探测；完整年度文件未下载。
- V2/V4 都为名义 30 m，但原点、范围不同。初始同数组索引比较被跳过；后续实际完成 220 个 32×32 地理窗口对照，按 V2 像元中心查找 V4 原生像元，不做双线性插值。
- 对照只接受非负且不同于各自 CAFA 文件 NoData 标记的整数，不借用 MODIS 填充值。修订前后全部 220 个对照结果逐列完全一致；旧结果保留在 history/d5_before_nodata_clarification。
- 发布页未明确 V4 许可证，不能沿用 V2 条款。发布方法含回溯/双向扰动信息，历史林龄不能假定只依赖当时观测。

这是版本可行性与数据质量检查，不是生态变化或林龄准确率结论。完整证据：D5_v4_feasibility.json、D5_v4_annual_accessibility.csv、D5_v2_v4_2019_geographic_comparison.csv。

来源：[发布方版本元数据](https://api.figshare.com/v2/articles/24464170/versions/5)。不联系作者；本轮没有正式切换或下载全部年度。
