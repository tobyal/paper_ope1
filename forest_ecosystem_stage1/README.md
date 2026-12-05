# Forest Ecosystems — Stage 1 数据获取

本目录独立于旧 `EcoFM-RAG-CF`，只执行真实数据获取与可行性检查。执行规范为 [docs/stage1_task.md](docs/stage1_task.md)。旧数据和实验保持不变。

Git 仓库仅发布代码、数据清单、验证记录和报告，不包含原始数据或认证文件。83 份逐文件校验侧车已汇总至 `data/metadata/verified_file_records.jsonl`。下文的数据目录链接与运行路径描述本机环境；克隆仓库后需要连接已有数据目录或按脚本重新下载，不能把清单当作数据本身。

- 报告：[reports/data_acquisition_report.md](reports/data_acquisition_report.md)
- 数据状态：[reports/data_availability.csv](reports/data_availability.csv)
- 质量核验：[reports/data_quality_report.md](reports/data_quality_report.md)
- 存储估算：[reports/data_storage_estimate.md](reports/data_storage_estimate.md)
- 原始文件与哈希：`data/metadata/file_inventory.csv`
- 下载历史：`data/metadata/download_manifest.jsonl`
- 分类编码/单位：[docs/product_semantics.md](docs/product_semantics.md)
- 外部缺口：[reports/manual_requirements.md](reports/manual_requirements.md)

`data/raw` 是指向 `F:/codex_data/forest_ecosystem_stage1/data/raw` 的目录链接。必须同时保留 F 盘原始数据；复制工程时不能误以为链接就是数据副本。

运行当前已验证环境：

```powershell
$stagePython = 'E:\codex_projects\paper_ope1\EcoFM-RAG-CF\.venv_round2a\Scripts\python.exe'
& $stagePython scripts/data_acquisition/download_all.py --mode pilot
& $stagePython scripts/data_acquisition/report.py
& $stagePython -m pytest tests -q
```

pilot 逐源运行，某源失败继续其他源。已验证文件按 SHA-256 复核后跳过，`.part` 按 HTTP Range 恢复。D1 先验证 2020，再执行其年度归档全量；D10 获取指定三个年度。两者文件清单总量已知，容量允许。

```powershell
& $stagePython scripts/data_acquisition/download_all.py --mode full --datasets D1 D10
```

其余源的全量模式需要经过实际空间筛选和大小确认的 JSONL 清单，字段至少为 `dataset`、`url`、`path`、`expected_bytes`、`required=true`、`china_selection_verified=true`，MODIS 还需 `asset`。传入清单及其 SHA-256 和存储预算；工具拒绝无空间确认、未知大小、额外波段及越出原始目录的文件。不会自动下载全球影像。

所有原始分辨率、整数值、比例因子、填充值及 QC 保留；本阶段不训练、不识别干旱事件、不计算生态结论、不执行最终重采样。D1 10/11/12 仍未赋予类别含义。

采样范围图使用本机已有基础 Python 的 matplotlib 3.8.4 生成，未向旧项目虚拟环境安装依赖：

```powershell
& 'D:\ProgramData\anaconda3\python.exe' scripts/data_acquisition/plot_coverage.py
```

全量候选检索包络为 `[73,2.5,136,54.5]`，依据 D1 实际瓦片范围向南修订；它包含境外和海域，需要进一步做空间筛选。原始 pilot 窗口、文件内容和研究时段没有因清单修订而更改。

下载完成后刷新质量检查和交付物：

```powershell
& $stagePython scripts/data_acquisition/audit_native.py
& $stagePython scripts/data_acquisition/audit_sif.py
& $stagePython scripts/data_acquisition/audit_reuse.py
& $stagePython scripts/data_acquisition/report.py
& $stagePython scripts/data_acquisition/validate_project.py --require-annual-archives
```

`audit_reuse.py` 需要本机已有 GEE 授权与清单内的旧 ERA5 文件，仅做只读核对。未完成 31 个 D1 年度时，不添加 `--require-annual-archives`；当前完成数和语义缺口会保留在报告中。
