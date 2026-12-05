# Stage 1 验证报告

实际执行：`python -m pytest tests -q --junitxml=reports/tests.xml`。

- 12 项测试，0 项失败。
- 本地 HTTP 测试验证 Range 续传和已验证文件跳过、MD5 不符不发布最终文件、已有未验证文件保护、签名 URL 脱敏。测试字节只用于临时目录中的协议测试，不进入科研数据目录。
- 已缓存文件必须匹配当前发布方清单的校验和；不匹配时保留原文件并报错，不静默跳过或覆盖。
- 原生窗口裁切无像元偏移，资产白名单排除不需要的波段。
- 真实 GPP 四个历史年份共 8 个文件的 SHA-256、原生窗口尺寸和 QC dtype 检查通过。
- GEE 与在线源 29 个原生数值逐项一致；填充值元数据和文件哈希检查通过。
- D1 类别保持 null；CAFA 明确使用 V2.0/记录版本 3 的真实 2019 栅格。
- `pip check`：No broken requirements found.

一条 Affine 运算接口的 PendingDeprecationWarning 已保留，当前裁切结果验证通过。未运行任何模型或干旱/生态科学实验。

压缩包完整性日志、逐文件源校验和、后续新增年度的状态以各 `.verified.json` 和 download_manifest.jsonl 为准。测试通过不代表全国全部数据已准备完毕。
