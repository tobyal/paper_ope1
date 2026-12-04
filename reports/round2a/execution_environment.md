# Round 2A 执行环境

时间：2026-12-05T03:52:42.532343+08:00。本机源码：`E:\codex_projects\paper_ope1\EcoFM-RAG-CF`。原始数据：`E:/codex_projects/paper_ope1/dataset`。
实际 Python：`E:\codex_projects\paper_ope1\EcoFM-RAG-CF\.venv_round2a\Scripts\python.exe`；3.12.4 | packaged by Anaconda, Inc. | (main, Jun 18 2024, 15:03:56) [MSC v.1929 64 bit (AMD64)]。系统：Windows-11-10.0.22631-SP0。
可用磁盘：189.21 GiB。依赖锁：`requirements-round2a-lock.txt`；`dependency_check.log` 为实际 pip check。

本地为第一轮交付目录，没有 `.git`。已有服务器仓库 `/mnt/sda/ubuntu/lkx/papers/paper_ope1`，基线分支 `main`，commit `0bd21295490fa7197c0731672edd184fc2954592`。修改前服务器工作区已实际核验；本轮增量源码已同步供兼容测试。未自动提交、reset、clean 或 push，OAuth 只留在本机。

| package         | version   |
|:----------------|:----------|
| earthengine-api | 1.7.55    |
| numpy           | 1.26.4    |
| pandas          | 2.2.3     |
| pyarrow         | 18.1.0    |
| scipy           | 1.14.1    |
| rasterio        | 1.4.3     |
| pyproj          | 3.8.0     |
| shapely         | 2.0.6     |
| geopandas       | 1.0.1     |
| statsmodels     | 0.14.4    |
| pytest          | 9.2.0     |

本机轻量环境没有安装 CUDA/Moirai；服务器复用第一轮环境执行兼容测试。模型单元测试如运行，仅含小型 CPU BiGRU 1 epoch 回归与已有官方 Moirai 冻结权重推理，不是 Round 2A 模型性能实验或大模型训练。
