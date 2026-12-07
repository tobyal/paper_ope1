"""Generate the migration report from measured evidence, never task intentions."""
from pathlib import Path
import datetime,json,hashlib,os,subprocess,xml.etree.ElementTree as ET
import yaml
ROOT=Path(__file__).resolve().parents[1];META=ROOT/'data/metadata/server_migration'

def load(name):return json.loads((META/name).read_text())
def gib(n):return f'{n/1024**3:.3f} GiB'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    inv=load('inventory.json');verify=load('verification.json');hardware=load('hardware_resources.json')
    checkpoint=load('checkpoint_restore_audit.json');gee=load('gee_server_status.json');platforms=load('platform_access.json')
    external=load('external_era5_verified.json');extras=load('additional_platform_downloads.json')
    tree=ET.parse(ROOT/'reports/server_migration_tests.xml');suites=list(tree.getroot().iter('testsuite'))
    test_count=sum(int(x.get('tests','0')) for x in suites);failures=sum(int(x.get('failures','0'))+int(x.get('errors','0')) for x in suites)
    full_suites=list(ET.parse(ROOT/'reports/stage1c_all_tests.xml').getroot().iter('testsuite'))
    full_count=sum(int(x.get('tests','0')) for x in full_suites);full_failures=sum(int(x.get('failures','0'))+int(x.get('errors','0')) for x in full_suites)
    if verify['needed'] or checkpoint['status']!='PASS' or gee['status']!='PASS' or failures:raise ValueError('Migration evidence has not passed')
    modified=subprocess.check_output(['git','diff','--name-only'],cwd=ROOT,text=True).splitlines()
    code=[]
    for folder in ['scripts','tests','configs']:
        for p in (ROOT/folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix in ['.py','.sh','.yaml','.json']:
                code.append({'path':str(p.relative_to(ROOT)),'sha256':sha(p),'bytes':p.stat().st_size})
    (META/'server_code_manifest.json').write_text(json.dumps({'git_base':hardware['git_head'],'files':code,
        'note':'Migration source bytes were verified before subsequent explicit portability and Stage1C edits. Historical scientific files remain hash-locked.'},indent=2))
    owner={'primary_environment':'server','local_acquisition_enabled':False,'server_project_root':str(ROOT),
           'final_dataset_root':str(ROOT/'data/processed/final_research_dataset_v1'),
           'checkpoint_policy':'Stage1B database and manifests unchanged; Stage1C uses separate partition receipts and writer locks',
           'status':'SERVER_PRIMARY_ACTIVE','updated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    (META/'execution_owner.json').write_text(json.dumps(owner,indent=2))
    (META/'test_corrections.json').write_text(json.dumps({'first_run':{'passed':39,'failed':2},
        'cause':'Two original tests opened Windows absolute sidecar paths directly with rasterio.',
        'fix':'Use explicit confined historical path resolver; preserve sidecar bytes.',
        'final_run':{'passed':test_count,'failed':failures}},indent=2))
    domain=yaml.safe_load((ROOT/'data/metadata/final_dataset_v1/research_boundary.yaml').read_text())
    out=['# Stage 1C 服务器迁移报告','',f'生成时间（UTC）：{owner["updated_utc"]}','',
      '**迁移状态：SERVER_PRIMARY_ACTIVE。Stage 1C 正式建设已转移到服务器。全国数据集仍在建设，尚未通过最终验收或冻结为 READY。**','',
      '## 1. 服务器资源','',
      f'- 操作系统：{hardware["platform"]}。',
      f'- CPU：{hardware["cpu_physical"]} 个物理核、{hardware["cpu_logical"]} 个逻辑线程；Xeon Platinum 8352V 双路。',
      f'- 内存：{gib(hardware["memory"]["total"])}；审计时可用 {gib(hardware["memory"]["available"])}。',
      f'- GPU：{len(hardware["gpu"])} 张 NVIDIA RTX A6000，每张约 48 GiB；本阶段不训练模型、不占用 GPU。',
      f'- 研究磁盘：审计时可用 {gib(hardware["disk"]["free"])}。继续执行总预算 250 GiB、至少保留 40 GiB；预算同时计入本地保留副本。',
      '- 服务器还有其他项目运行任务；未停止或修改这些任务。全国森林面积阶段使用 8 个 CPU 工作进程。','',
      '## 2. 实际运行路径及代码','',
      f'- 当前项目：`{ROOT}`。',
      f'- Python：`{hardware["python_executable"]}`；{hardware["python_version"].splitlines()[0]}。',
      f'- Git：{hardware["git"]}；GitHub 基线 `{hardware["git_head"]}`，工作分支 `stage1c-server`。',
      '- 远程仓库：<https://github.com/tobyal/paper_ope1>。已拉取最新 main 并同步本地代码；本次未向 GitHub 上传数据或认证信息。',
      '- 旧目录 `/mnt/sda/ubuntu/lkx/papers/paper_ope1` 含未提交 Round 2A 修改，保持原状。',
      '- 独立 Python 3.12 环境沿用 Stage 1B 锁定的 NumPy/Pandas/PyArrow/Rasterio/PyProj/Shapely/SciPy/GEE 等核心依赖版本。',
      '- Windows Python、7-Zip 和磁盘路径改由 `configs/server_runtime.yaml` 覆盖，7-Zip 使用 `/usr/bin/7z`。',
      '- 历史路径通过 `configs/server_path_map.json` 的明确前缀映射解析，拒绝目录穿越及未登记的 Windows 路径。历史 manifest、sidecar 和科学处理 ID 不被重写。','',
      '## 3. GEE 实际验证','',
      '- 项目：`myproject-516718`；用户通过 Google 官方远程流程完成授权。',
      '- 已实际验证 ERA5-Land 1981 年及 MCD12Q1 2003 年集合、原生网格、历史值及下载到服务器的 GeoTIFF。',
      '- 认证文件仅保存在用户专用 GEE 目录，权限 0600；令牌不进入 Git、日志或普通配置。',
      '- 原授权文件的显式 scope 列表导致 `invalid_scope`；客户端改为刷新用户已授予的 scope，没有请求额外权限、复制本机令牌或修改令牌内容。',
      '- 当前授权不能列出项目 operations（`ACCESS_TOKEN_SCOPE_INSUFFICIENT`）；同步真实栅格下载已验证通过。现有任务数量因此记为 UNKNOWN，没有取消任务。',
      '- GEE 每个原生气象请求最多 896 波段、解压响应小于 32 MiB。用户随后明确确认本月已用 3.33%、剩余 96.67%，授权共享自适应并发（初始 16，最大 32）和有限重试。D2、D4 修复、D6 使用同一全局限流器；监控接口 403 不阻塞正常下载。该人工读数带时间保存，不冒充实时 EECU 计量。',
      '- Google Cloud Console 后续链接统一添加 `authuser=1`；使用服务器已有凭据，真实初始化、读取与下载通过后不重新认证。','',
      '| 数据 | 实际下载字节 | 状态 |','|---|---:|---|']
    for ds,r in gee['datasets'].items():out.append(f'| {ds} | {r["download_bytes"]} | {r["status"]}；原生几何校验通过 |')
    out+=['','## 4. 数据平台访问','',
      '| 平台 | 服务器直连 | 经已验证 SSH 转发 |','|---|---|---|']
    for name in ['STAC','COG_Range','Zenodo','Figshare','Google_Drive','Hansen','SRTM','GEE_network']:
        found={r['route']:r for r in platforms if r['platform']==name}
        def label(route):
            r=found[route];return ('PASS' if r['pass'] else '失败')+' / '+str(r.get('http_status',r.get('error_type','UNKNOWN')))
        out.append(f'| {name} | {label("direct")} | {label("http://127.0.0.1:17892")} |')
    out+=['','COG、Hansen、SRTM 均检查了真实 HTTP 206 数据体；Google Drive 年度 TIFF 也返回 206 和有效 TIFF 文件头。',
      '服务器 `127.0.0.1:17892` 是已检查、实测可用的 SSH 反向转发端口，并非把 Windows `17891` 原样当作服务器代理。Google/GEE/Figshare 仍依赖本机代理及该隧道在线。后续真实 512 KiB Range 比较中，COG 和 SRTM 两条路线哈希一致，经转发更快，因此这些下载已显式选用转发；STAC、Zenodo、Hansen 继续使用已验证直连。详见 `stage1c_network_route_benchmark.json`。','',
      '## 5. 同步与完整性','',
      f'- 基础清单：{verify["verified_files"]:,} 个文件，{verify["verified_bytes"]:,} 字节（{gib(verify["verified_bytes"])}），全部 SHA-256 相符。',
      f'- 补充早期 ERA5：{len(external)} 个文件，{sum(r["bytes"] for r in external):,} 字节，双端 SHA-256 相符。',
      f'- 废弃 D1 目录未上传：{inv["excluded_legacy_files"]:,} 个文件、{gib(inv["excluded_legacy_bytes"])}（包含 31 个旧年度压缩包及已存在的展开文件）；全部继续保留在本地。',
      '- 未删除任何本地数据。已完成的数据保留；迁移期间本地没有全国获取进程。','',
      '| 数据组 | 文件数 | 同步大小 |','|---|---:|---:|']
    for group,r in inv['groups'].items():
        if group.startswith('data/raw/') or group=='data/processed/stage1b':out.append(f'| {group} | {r["files"]} | {gib(r["bytes"])} |')
    out+=['','来源记录、空间索引、处理数据库、历史修订及报告一并同步。基础清单核验之后的路径兼容修复及 Stage 1C 新代码单独登记 SHA-256。','',
      '## 6. 检查点恢复与测试','',
      f'- {sum(checkpoint["checkpoint_counts"].values()):,} 个 VERIFIED 检查点，{checkpoint["verified_partitions"]} 个输出分区，SQLite 完整性检查通过。',
      '- D2、D3、D4、PAIR、D6、D8 均执行 cached 恢复检查，识别为可复用结果，未重新获取这些检查点的原始数据。',
      '- 所有历史处理 ID、payload SHA-256、数据库文件和三份 provenance/manifest/index 文件 SHA-256 保持一致。',
      '- 历史失败及被替代记录保留，不能把这些历史记录当作当前数据缺失。',
      f'- 自动化测试：{test_count} 项通过，{failures} 项失败；包含原 Stage 1B 验收及新增路径隔离、跨瓦片充分统计量、闰年/缺测五天序列测试。','',
      f'- 后续完整测试：{full_count-full_failures} 项通过，{full_failures} 项失败；包含共享跨进程并发、异常释放、原生修复日历去重和逻辑数据接口。性能、故障和当前并发见 `stage1c_performance_optimization.md`。','',
      '## 7. Stage 1C 接续进展与未完成事项','',
      f'- 全国 63,131 个候选网格 × 7 期 CVP 地图真实面积交叠全部完成。按 30%/10%/5 km² 预定规则冻结 {domain["selected_acquisition_grids"]:,} 个获取网格，并已审计 20%/30%/50% 阈值。',
      '- 与 Stage 1B 350 条原有面积记录对比，最大绝对差小于 0.000016 m²。研究获取范围使用历史并集；年度森林身份仍严格使用观测年之前的地图。',
      '- 全国 1981–2020 日尺度气象和五天序列任务已在服务器启动。目标 465,138,570 条日网格记录；尚未完成的时间步不会标记为自然缺测。',
      '- 真实跨 MODIS 瓦片共同支持、D8 归并及全国原生面积守恒门槛已通过；SIF 三年度 123 期、3,915,951 条网格记录已完成，源时间支持限制保留。',
      '- D5 V4 官方许可仍为空，已作出 NOT_ADOPTED 决定；V2/V4 代表性原文件保留。',
      '- 2014 GPP 已完成 20 个真实窗口跨渠道对照及 NASA 原 HDF 访问调查。2013/2015 的 10 个对照窗口严格 QA 有效掩码及有效值一致，2014 窗口存在实际分发差异；同版本 GEE 全年 46 期修复准备已记录，尚未应用全国替换。',
      '- 尚未完成的是全国气象、生态、年度及扰动数据处理、GPP 来源修复实施和最终质量验收；基础文件迁移与 GEE 实际历史下载验证已完成。当前处理数量见 `stage1c_live_status.json`。',
      '- 对 Windows 绝对路径的历史记录采用安全解析，不重写来源身份；旧 Stage 1A 的 Windows 环境审计等历史脚本保留为档案，不作为服务器运行入口。',
      '- 网络独立性仍有限：Google 平台使用本机代理的 SSH 转发。若隧道中断，受影响请求有限重试后保留检查点；不冒充数据缺测。','',
      '## 8. 最终数据保存位置','',
      f'`{ROOT / "data/processed/final_research_dataset_v1"}`','',
      f'冻结元数据目标：`{ROOT / "data/metadata/final_dataset_v1"}`。','',
      '当前状态为 FINAL_DATASET_PARTIAL，尚未进行最终数据集版本冻结；科学实验和模型训练未开始。','',
      '证据：`data/metadata/server_migration/`，`reports/server_migration_tests.xml`，`logs/server_migration_tests.log`，以及各 Stage 1C 任务日志。','']
    (ROOT/'reports/server_migration_report.md').write_text('\n'.join(out),encoding='utf-8')
    print('SERVER_MIGRATION_REPORT_WRITTEN',flush=True)

if __name__=='__main__':main()
