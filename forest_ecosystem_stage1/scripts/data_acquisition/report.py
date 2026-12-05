"""Generate deliverables from current verified files, never from planned task counts."""
import json,csv,datetime,collections,re,math
import numpy as np,pandas as pd
from common import *

def proofs():
    result=[]
    for p in RAW.rglob('*.verified.json'):
        j=json.loads(p.read_text(encoding='utf-8'));target=Path(j['path'])
        if j.get('status')=='SAMPLE_VERIFIED' and target.exists() and target.stat().st_size==j['actual_bytes']:result.append(j)
    return result

def inventory(items):
    rows=[]
    for j in items:
        t=j.get('time',{});nc=j.get('netcdf',{});v=nc.get('variables',{}).get('time',{});dates=j.get('source_dates_ms')
        start=v.get('actual_start') or t.get('start_datetime') or t.get('datetime');end=v.get('actual_end') or t.get('end_datetime') or t.get('datetime')
        if dates:start=str(pd.to_datetime(min(dates),unit='ms'));end=str(pd.to_datetime(max(dates),unit='ms'))
        if not start and j.get('year'):start=end=str(j['year'])
        rows.append({'dataset':j['dataset'],'path':j['path'],'filename':Path(j['path']).name,'actual_bytes':j['actual_bytes'],'sha256':j['sha256'],'publisher_checksum':j.get('checksum'),'publisher_checksum_verified':j.get('checksum_verified',False),'status':j['status'],'actual_start':start,'actual_end':end,'source_item':j.get('source_item'),'asset':j.get('source_asset'),'origin':'native_window' if j.get('native_window') else 'downloaded_source','native_resolution_preserved':True})
    pd.DataFrame(rows).to_csv(META/'file_inventory.csv',index=False)
    return rows

def estimates(items):
    rows=[]
    for key in ['D1','D10']:
        files=json.loads((META/f'{key}_files.json').read_text(encoding='utf-8'));required=[x for x in files if x['required']]
        rows.append({'dataset':key,'estimated_bytes':sum(x['expected_bytes'] for x in required),'basis':'publisher exact compressed/source sizes','scope':'all requested annual source files','precision':'EXACT_FILE_LIST'})
    national=json.loads((META/'MODIS_national_tile_probe.json').read_text(encoding='utf-8'));tiles=len(set(re.search(r'h\d{2}v\d{2}',x['id']).group() for x in national['features']))
    for key,steps,width in [('D3',46*18,14),('D4',46*18,3),('D8',242,3)]:
        p=[x for x in items if x['dataset']==key];year_groups=collections.defaultdict(int)
        for x in p:year_groups[x['source_item']]+=x['source_full_bytes']
        mean=float(np.mean(list(year_groups.values()))) if year_groups else None
        rows.append({'dataset':key,'estimated_bytes':round(mean*tiles*steps) if mean else None,'basis':f'{tiles} actually queried China-envelope MODIS tiles x {steps} nominal slots x pilot full-asset mean bytes; one humid-region tile sampled','scope':'entire intersecting native tiles; exact forest crop can reduce size after D1 mapping is known','precision':'PLANNING_ESTIMATE_NOT_COMPLETE_MANIFEST','uncompressed_upper_bytes':tiles*steps*2400*2400*width})
    plan=json.loads((META/'D2_regional_download_plan.json').read_text(encoding='utf-8'));rows.append({'dataset':'D2','estimated_bytes':plan['envelope_uncompressed_bytes'],'basis':'native 0.1-degree envelope pixels x 14610 days x 7 float32 variables','scope':'40 years, bounding-envelope upper footprint; native monthly partitions','precision':'UNCOMPRESSED_ESTIMATE'})
    for key in ['D7','D9']:
        files=json.loads((META/f'{key}_tiles.json').read_text(encoding='utf-8'));rows.append({'dataset':key,'estimated_bytes':sum(x.get('expected_bytes') or 0 for x in files),'basis':'actual S3 listing sizes' if key=='D7' else 'actual HTTP HEAD sizes, missing tile separately recorded','scope':'China envelope candidate tiles; requires final spatial selection','precision':'CANDIDATE_SUM_NOT_FINAL_CHINA_VOLUME'})
    rows.append({'dataset':'D5','estimated_bytes':1994703008*18,'basis':'18 x actual 2019 file size; V2.0 other annual assets unresolved','scope':'2003-2020 annual CAFA V2.0','precision':'LOW_CONFIDENCE_PROXY'})
    rows.append({'dataset':'D6','estimated_bytes':tiles*18*2400*2400*2,'basis':'two native uint8 bands x 18 annual slots x envelope MODIS tile count','scope':'native source encoding; GEE pilot exports lossless uint16 with explicit fill','precision':'UNCOMPRESSED_ESTIMATE'})
    pd.DataFrame(rows).sort_values('dataset',key=lambda x:x.str[1:].astype(int)).to_csv(REPORT/'storage_estimate.csv',index=False);return rows

def availability(items):
    rows=[]
    for key,spec in REGISTRY.items():
        f=[x for x in items if x['dataset']==key and x['status']=='SAMPLE_VERIFIED'];p=META/'status'/f'{key}.json';state=json.loads(p.read_text(encoding='utf-8')) if p.exists() else {'status':'NOT_STARTED'}
        new_years=sorted(set(int(x['year']) for x in f if x.get('year')) | {int(x['source_item'].split('.A')[1][:4]) for x in f if x.get('source_item')})
        external_years=[]
        if key=='D2' and (META/'D2_reusable_external_files.json').exists():
            external=json.loads((META/'D2_reusable_external_files.json').read_text(encoding='utf-8'))
            external_years=sorted({int(x['start'][:4]) for x in external if x.get('status')=='SAMPLE_VERIFIED' and Path(x['path']).is_file()})
        years=sorted(set(new_years)|set(external_years))
        target=list(range(spec['years'][0],spec['years'][1]+1)) if 'years' in spec else []
        missing=[y for y in target if y not in years]
        if key=='D1':
            state['status']='PARTIAL_DOWNLOADED' if len(f)>1 else 'SAMPLE_VERIFIED' if f else state['status'];blocker='CLASS_MAPPING_PENDING; 10/11/12 remain null, user confirmed. '+('All 31 requested archives acquired; semantic validation remains open.' if len(f)==31 else 'Annual archive acquisition is incomplete.')
        elif key=='D5':blocker='Pinned V2.0 exists for 2019; author annual Drive now exposes V4.0, remaining V2.0 years unavailable from verified public link.'
        elif key=='D10':blocker='2018 product starts 2018-05-01; no January-April observations.'
        else:blocker='Pilot native samples only; full temporal and national footprint not acquired.'
        if key=='D10':state['status']='COMPLETE_VERIFIED' if len(f)==3 else 'PARTIAL_DOWNLOADED' if f else state['status']
        requested_file_set_complete=(key=='D1' and len(f)==31) or (key=='D10' and len(f)==3)
        # A complete published file set is not complete calendar coverage or semantic readiness.
        rows.append({'dataset':key,'name':spec['name'],'priority':spec['priority'],'status':state['status'],'verified_files':len(f),'verified_saved_bytes':sum(x['actual_bytes'] for x in f),'target_years':str(spec.get('years','static')),'sample_years':','.join(map(str,years)),'new_download_sample_years':','.join(map(str,new_years)),'external_readonly_sample_years':','.join(map(str,external_years)),'years_without_any_sample':','.join(map(str,missing)),'full_requested_annual_file_set_complete':requested_file_set_complete,'full_national_time_series_complete':False,'limitation':blocker})
    pd.DataFrame(rows).to_csv(REPORT/'data_availability.csv',index=False);return rows

def run():
    items=proofs();inv=inventory(items);est=estimates(items);available=availability(items)
    timestamp=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S Asia/Shanghai')
    saved=sum(x['actual_bytes'] for x in items);disk_bytes=0
    for p in RAW.rglob('*'):
        try:
            if p.is_file():disk_bytes+=p.stat().st_size
        except FileNotFoundError:
            # A live downloader may atomically rename .part between enumeration and stat.
            continue
    table=['|数据|状态|已验证文件|已保存 GiB|','|---|---|---:|---:|']+[f"|{r['dataset']} {r['name']}|{r['status']}|{r['verified_files']}|{r['verified_saved_bytes']/1024**3:.3f}|" for r in available]
    text=f'''# Stage 1 真实数据获取报告

更新：{timestamp}。本报告由现有文件及验证记录生成；进行中的下载将在下一次运行报告入口时更新。

当前仅进行数据获取与可行性检查。未开展训练、预测、干旱事件识别、生态结论分析或最终 0.1° 重采样。旧项目及此前约 31.75 GiB 数据保持不变。

## 当前结果

{chr(10).join(table)}

已保存且有校验记录的源文件/原生窗口共 {len(items)} 个，合计 **{saved/1024**3:.3f} GiB**；原始数据目录当前文件占用约 **{disk_bytes/1024**3:.3f} GiB**，后者另含已解压副本、元数据侧车和未完成的 `.part` 文件。COG HTTP Range 网络传输量大于小窗口文件体积，未伪称已测量全部网络流量。完整文件明细见 `data/metadata/file_inventory.csv`。

## 已有资源与隔离

新项目：`{ROOT}`。原始文件实际位于 `{RAW.resolve()}`，由项目内 `data/raw` 目录链接访问。
复用原 Python 3.12 环境、GEE 本地凭据和 `myproject-516718` 项目；凭据不复制、不写入日志。
旧 ERA5 1981 季度文件已按 SHA-256、变量和原生仿射核验，作为只读外部引用登记在 `D2_reusable_external_files.json`。由于旧 TIFF 未写逐波段名称，又按原导出清单核对两个季度首末日的 7 个变量，共 28 个原生源值与 GEE 完全一致（`external_era5_source_crosscheck.json`）。旧文件不复制、不修改，体积不计入本轮下载；数据状态表单独列出复用样本年份。旧 CVP 七期图和 MOD13Q1 与本次 D1/D3 产品不同，不替换新数据；既有重采样或 NDVI 结果不作为本阶段原始数据。详见 `existing_reusable_assets.csv`。

## 数据源、版本及时间覆盖

- D1：[Zenodo v2](https://zenodo.org/records/15559086) 的 31 个年度 `.7z` 清单总量精确为 23,153,996,256 字节，当前已校验 **{sum(x['dataset']=='D1' for x in items)}/31** 个年度。2020 首先下载并通过发布方 MD5、7-Zip 全成员 CRC 检验，解压为 3,516 个原生 GeoTIFF。实测试验瓦片仅发现 10、11、12，NoData=-128；用户确认类别对应尚未验证。`D1_class_mapping.yaml` 保持三个映射为 null，禁止生成 PF/NF 掩膜。原始文件集合完成与类别语义通过分别登记；分类未验证时数据集仍为 PARTIAL_DOWNLOADED。其他年度以各自文件校验记录为准，未完成文件不计入已验证数。
- D2：ERA5-Land 7 个指定变量已获取 **2003-07-01—2003-07-07** 原生 0.1° 小窗口，保留 K、m、J/m²、m³/m³ 原始单位；未执行单位转换、月聚合或水文建模。已生成 1981—2020 年按月与原生空间块的计划。
- D3：MOD09A1.061 仅下载红、近红外、蓝、反射率 QC、状态 QC、观测日序 6 个资产，四个指定年份各一个 8 日合成窗口。原始整数与质量位保持逐值一致；未计算 EVI。
- D4：Planetary Computer 中 **2003、2010、2018、2020** 的 Terra MOD17A2HGF.061 真实历史资产均可访问，已获得 Gpp_500m 和 Psn_QC_500m 共 8 个原生窗口，未用其他 GPP 产品替代。GPP 是产品的 8 日累计量，原始整数保留；STAC 的比例因子 0.0001 与 kg C/m² 单位单独登记。该产品包含输入缺失填补处理，不声称它是直接观测的无模型 GPP。
- D5：CAFA V2.0 锁定 [Figshare 记录版本 3](https://api.figshare.com/v2/articles/24464170/versions/3)，2019 文件 1,994,703,008 字节，发布方 MD5 已验证。实测原生 Albers、30 m、int16、NoData=32767；作者定义非森林=-1、扰动当年林龄=0。不能把 2019 栅格当作其他年份。当前通用 DOI 返回 V4.0；历史 V2.0 说明链接的作者 Drive 也已经是 V4 文件，未自动替换。
- D6：MCD12Q1.061 的 LC_Type1/QC 四个指定年份原生 500 m 窗口已取得。LC_Type1 使用 IGBP，QC 为类别标志，不能套用其他 MODIS 产品的位编码。GEE 导出为无损 uint16，填充值显式设为 65535。
- D7：匿名 S3 清单及 N28E118 原生 SRTM 瓦片已下载。候选清单是中国检索包络，包含边界外部分，不能直接当作最终中国森林瓦片集合；未下载全球 SRTM。
- D8：MCD64A1.061 是 Terra/Aqua 合成产品；已修正单平台筛选导致的空查询。四个历史年份 Burn_Date/QA 原生窗口已取得。Burn_Date 原始 0、日序和特殊填充值保持不变。
- D9：[GFC-2025-v1.13 官方页](https://storage.googleapis.com/earthenginepartners-hansen/GFC-2025-v1.13/download.html) 的 lossyear/datamask 清单和 30N_110E 两个完整原生瓦片已取得，服务器 `x-goog-hash` 中的 MD5 已实测匹配；0—25 的原始损失年值不截断，后续才按研究截止年筛选。datamask 0=无数据、1=陆地、2=持久水体，以官方说明为准。SRTM 响应未给出可用发布方校验和，未把其 multipart ETag 当作 MD5。
- D10：[指定 Zenodo 记录](https://zenodo.org/records/22766916) 的三个文件总量 3,747,995,054 字节，下载与完成状态见上表。2018 文件实测只有 31 个时间步，2018-05-01—2018-12-27 的区间起始日期，不能称为全年。sif_dc 的原始 int16、比例因子约 0.0001、填充值 -32768，n 计数及云量字段均保留，单位见每个 NetCDF 验证侧车。

## 原生空间与质量校验

空间审计发现 D1 发布瓦片南界接近北纬 3°，已将全量规划检索包络从 `[73,18,135.5,54]` 扩展为 `{CFG['discovery_bbox']}`，纳入南部瓦片。该保守包络包含境外和海域，只用于候选发现与上界估算，不等于行政边界或森林掩膜。修订证据见 `region_planning_revision.json`；pilot 原始文件未改动。

![实际源瓦片与pilot范围](pilot_spatial_coverage.png)

全部下载保留产品原生分辨率。PC COG 窗口仅做整数像元裁切，写出后逐值比对，含 QC 位；源仿射与 STAC 原生仿射、6371007.181 m MODIS 球半径均核验。GEE 与在线源的 29 个原生像元—日期—变量值通过单次批量请求核对一致，详见 `gee_native_value_crosscheck.json`。GEE 导出 MODIS TIFF 的 CRS 解码存在已知球体解释差异，因此保留在线原生投影及经过验证的 affine，后续不能仅凭 GDAL WKT 默认解释重投影。

`native_sample_quality.csv` 给出 PC 样本的缺失、原始数值范围、QC 原始分布与观测日序检查；`gee_native_sample_quality.csv` 逐波段检查 ERA5-Land 和土地覆盖的缺失、非有限值及未定义类别。未降低 QA 阈值填补数据，未对不同产品进行拼接。下载的 SHA-256、MD5（发布方提供时）、文件大小、CRS、比例因子、offset、nodata、变量名及实际时间均保存于文件侧车和清单。权威类别说明保存在 `categorical_definitions.yaml`，D1 映射仍为空。

`sif_native_coverage.csv` 逐时间步登记中国检索包络内 SIF、云量和观测数的有效值数量，保留负 SIF；它是数据覆盖检查，不是森林样本统计或生态结论。`data_availability.csv` 区分发布方指定年度文件集合是否齐全与完整日历覆盖：三个 SIF 文件全部校验通过仍不补足 2018 年 1—4 月。

## 缺失、认证、错误与恢复

GEE 认证当前可用；NASA Earthdata/LAADS 环境凭据和 netrc 未发现。因为 GPP 主源可用，未使用 NASA 备用源，也不需要用户提供密码、Token 或 OAuth 密钥。

D1 仍需作者权威类别图例；用户已确认 CLASS_MAPPING_PENDING。D5 仍需作者提供 2003—2020 年的 V2.0 归档（除已取得 2019 外），当前 Drive V4 不能替代。D2/D3/D4/D6/D8 的样本不代表全部时空范围；所有缺年与范围限制列于 `data_availability.csv`。

一次 PC 签名服务 HTTP 429 已记录，并通过有限退避、容器 SAS 仅内存缓存以及已验证文件跳过恢复。重启下载器后使用现有 `.part` 的 Range 断点；若服务器忽略 Range、ETag 改变、大小或校验和不符，则保留现场并停止该文件，不静默覆盖。初始 D8 单平台空查询和 CAFA 当前版本差异均已保留审计证据。

Hansen 候选资产中的 `lossyear_20N_130E` 返回 HTTP 404；完整响应状态和文件大小见 `D9_tile_manifest.csv`。候选瓦片尚未通过最终中国空间筛选，不能将缺失文件自动填零或认定没有森林损失。当前已取得的 30N_110E 两层文件不受此问题影响。

旧 ERA5 源值复核的首个请求因 `maxPixels=4` 小于 7 波段计数而失败；将该单点检查上限设为 64 后，同四个日期—点位的批量核验成功，未扩大空间范围。失败与重试日志均保留。GEE 实际 EECU 未从计费接口取得，记录为 UNKNOWN，不以下载文件大小冒充计算消耗。

## 下一阶段就绪判断

**D1—D4 尚不足以开始全国尺度数据处理或生态研究。** D2/D3/D4 的原生读取、质量字段和历史可访问性已经可行；D1 数字标签尚不能解释为 PF/NF，且全国完整历史气象、反射率和 GPP 尚未取得。可继续文件校验、目录规划和下载器维护；本轮不执行最终重采样、事件建模或科学分析。

## 复现与测试

入口：`scripts/data_acquisition/download_all.py --mode pilot`；实际本轮已逐数据源运行同一下载模块。全量 D1/D10 使用 `--mode full --datasets D1 D10`；其他全量文件需先形成经过空间筛选和文件大小审核的清单，再使用 `--manifest`、`--manifest-sha256` 与存储预算参数，防止将全球资产直接纳入下载。
当前测试结果见 `test_report.md` 和 `tests.xml`。断点、校验失败不发布、已有文件保护、签名 URL 脱敏、原生像元裁切、真实历史 GPP 文件和 CAFA 版本约束均有检查。日志位于 `logs/data_acquisition.log`。更新本报告：运行 `scripts/data_acquisition/report.py`。
完整性复核入口：`scripts/data_acquisition/validate_project.py`；D1 全部年度完成后加 `--require-annual-archives`。输出 `data_quality_report.md` 和 `project_validation.json`，重新计算文件 SHA-256 与发布方校验和。
'''
    (REPORT/'data_acquisition_report.md').write_text(text,encoding='utf-8')
    lines=['# 全量存储估算','',f'更新时间：{timestamp}。候选区域使用检索包络，不等同于最终国界或森林掩膜。','', '|数据|估算 GiB|依据|精度/限制|','|---|---:|---|---|']
    for e in sorted(est,key=lambda x:int(x['dataset'][1:])):lines.append(f"|{e['dataset']}|{e['estimated_bytes']/1024**3:.2f}|{e['basis']}|{e['precision']}|")
    lines+=['','D3/D4/D8 的压缩估算来自实际 COG 总文件大小，具有区域和季节偏差；不是已经下载的体积。精确完整清单未审核前不启动全国 MODIS 下载。原生全部瓦片的未压缩上界见 storage_estimate.csv。','',f"当前 F 盘可用约 {shutil.disk_usage(RAW).free/1024**3:.2f} GiB，最低保留 {CFG['minimum_free_gib']} GiB。D1 的 23.15 GB 压缩文件和 D10 的 3.75 GB 满足容量条件；D1 解压 2020 年实际约 0.774 GB，其他年份保持已校验压缩包。CAFA 代表年度约 1.995 GB，未自动获取其他版本或未知体积的整个目录。"]
    (REPORT/'data_storage_estimate.md').write_text('\n'.join(lines),encoding='utf-8');log('REPORTS_UPDATED',verified_files=len(items),saved_bytes=saved)

if __name__=='__main__':run()
