"""Revalidate local CVP evidence, preserve all legacy bytes, and activate documented CVP."""
import csv,json,shutil,zipfile,xml.etree.ElementTree as ET
import numpy as np,pandas as pd,rasterio
from common import *
from verify_downloads import raster_info

YEARS=[1990,1995,2000,2005,2010,2015,2020]
DOCUMENT_SHA='5fe9601d0e0408201b35020c985a88f35bdf457a9a6dda26a09ea81876a7d0f9'
ARCHIVES={'China_Forest_Planted_Natural_Map_1990_2020.zip':'9e13e6c5ccd9fefc15238b9c0cd7a77828a63c76e0ae856fa83212b08828247d','cvp_pnfm_description_doc.zip':'cde5311183b7e8960113ac31e7eae70bd0c9393b92640ae6b1c317cde8db9cb7'}

def document_codes(path):
    if hash_file(path)!=DOCUMENT_SHA:raise ValueError('Original CVP description hash mismatch')
    with zipfile.ZipFile(path) as z:root=ET.fromstring(z.read('word/document.xml'))
    ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'};tables=[];mapping={}
    for table in root.findall('.//w:tbl',ns):
        rows=[[''.join(cell.itertext()) if False else ''.join(t.text or '' for t in cell.findall('.//w:t',ns)) for cell in row.findall('w:tc',ns)] for row in table.findall('w:tr',ns)]
        tables.append(rows)
        for row in rows:
            if len(row)>=2 and row[0] in ['2','33']:mapping[int(row[0])]=row[1].strip()
    if mapping!={2:'Natural forest',33:'Planted forest'}:raise ValueError('Documentary classification table does not match expected CVP mapping')
    return mapping,tables

def preserve_copy(source,destination):
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        if hash_file(source)!=hash_file(destination):raise ValueError('Existing CVP target differs; retained without overwrite')
    else:shutil.copy2(source,destination)
    if hash_file(source)!=hash_file(destination):raise ValueError('CVP byte-preserving copy mismatch')

def run():
    old=Path(CFG['existing_project_root']);prior=json.loads((old/'reports/round2a/cvp_codes.json').read_text(encoding='utf-8'));doc=Path(prior['documentation_path'])
    mapping,tables=document_codes(doc);archive_evidence=[]
    for name,expected in ARCHIVES.items():
        path=ROOT.parent/'dataset'/name;actual=hash_file(path)
        if actual!=expected:raise ValueError('CVP original archive SHA mismatch: '+name)
        with zipfile.ZipFile(path) as z:
            bad=z.testzip()
            if bad:raise ValueError('CVP archive member CRC mismatch: '+bad)
        archive_evidence.append({'path':str(path),'sha256':actual,'bytes':path.stat().st_size,'zip_crc':'PASS','read_only_external_source':True})
    historic=pd.read_csv(old/'reports/round2a/cvp_year_manifest.csv');rows=[];target=RAW/'forest_type_cvp'
    for year in YEARS:
        previous=historic.loc[historic.year==year].iloc[0];path=Path(previous['path']);digest=hash_file(path)
        if digest!=previous.sha256:raise ValueError('CVP native file differs from historical record')
        with rasterio.open(path) as ds:
            counts={}
            for _,window in ds.block_windows(1):
                values,n=np.unique(ds.read(1,window=window),return_counts=True)
                for value,count in zip(values,n):counts[int(value)]=counts.get(int(value),0)+int(count)
            known=set(counts)-{int(ds.nodata)}
            if known!={2,33} or ds.nodata!=-128 or ds.res!=(1000.,1000.):raise ValueError('Unexpected CVP categorical encoding or native resolution')
            expected_size=(4815,4045) if year<=2010 else (7466,4812) if year==2015 else (6545,4276)
            if (ds.width,ds.height)!=expected_size:raise ValueError('CVP native dimensions mismatch')
            if 'Albers' not in ds.crs.to_wkt() or abs(ds.crs.to_dict().get('a',6378245)-6378245)>1:raise ValueError('CVP equal-area CRS not verified')
            area=abs(ds.transform.a*ds.transform.e-ds.transform.b*ds.transform.d)
            row={'dataset_id':'D1','product_version':'CVP_v1_1km','year':year,'filename':path.name,'original_path':str(path),'path':str(target/path.name),'bytes':path.stat().st_size,'sha256':digest,'crs_wkt':ds.crs.to_wkt(),'affine':json.dumps(list(ds.transform)[:6]),'bounds':json.dumps(list(ds.bounds)),'resolution_m':1000,'width':ds.width,'height':ds.height,'nodata':ds.nodata,'class_values':json.dumps(sorted(known)),'natural_pixels':counts[2],'planted_pixels':counts[33],'natural_area_m2':counts[2]*area,'planted_area_m2':counts[33]*area,'valid_mapped_forest_pixels':counts[2]+counts[33],'nodata_pixels':counts[-128],'unknown_class_pixels':0,'valid_fraction_of_raster_extent':(counts[2]+counts[33])/(ds.width*ds.height),'license':'CC-BY-NC-4.0','documentation_sha256':DOCUMENT_SHA,'semantic_validation':'VERIFIED','no_resampling':True}
        preserve_copy(path,target/path.name)
        proof={'dataset':'D1','product_version':'CVP_v1_1km','year':year,'path':str(target/path.name),'filename':path.name,'actual_bytes':row['bytes'],'sha256':digest,'checksum':'sha256:'+str(previous.sha256),'checksum_verified':True,'status':'SAMPLE_VERIFIED','source_url':'https://doi.org/10.12199/nesdc.ecodb.rs.2024.025','source_mode':'verified_local_reuse','original_path':str(path),'documentation_sha256':DOCUMENT_SHA,'semantic_validation':'VERIFIED','class_mapping':mapping,'raster':raster_info(target/path.name),'acquired_utc':now()}
        save_json((target/path.name).with_suffix('.tif.verified.json'),proof);ledger(proof);rows.append(row)
    preserve_copy(doc,target/'Data description.docx')
    pd.DataFrame(rows).to_csv(META/'D1_cvp_inventory.csv',index=False)
    pd.DataFrame([{'dataset_id':'D1','product_version':'CVP_v1_1km','expected_year':y,'available':any(x['year']==y for x in rows),'interpolated_annual_identity':False} for y in YEARS]).to_csv(META/'D1_cvp_year_coverage.csv',index=False)
    for name in ['D1_files.json','D1_source.json','D1_class_mapping.yaml','D1_native_footprint.json','D1_2020_native_tile_inventory.csv']:
        path=META/name;legacy=META/name.replace('D1_','D1_legacy_',1)
        if path.exists() and not legacy.exists():shutil.copy2(path,legacy)
    legacy={'dataset_id':'D1_legacy','doi':'10.5281/zenodo.15559086','status':'DEPRECATED','reason':'CLASS_MAPPING_UNVERIFIED','use_for_scientific_analysis':False,'retained_directory':str(RAW/'forest_type'),'original_sidecar_ids_preserved':True,'count_in_active_D1_completion':False,'updated_utc':now()}
    save_json(META/'D1_legacy_status.json',legacy);status('D1_legacy','DEPRECATED',reason='CLASS_MAPPING_UNVERIFIED',use_for_scientific_analysis=False)
    semantics={'dataset_id':'D1','product':'CVP_v1_1km','doi':'10.12199/nesdc.ecodb.rs.2024.025','product_version':'v1.0','authors':['Cheng Kai','Guo Qinghua'],'expected_years':YEARS,'expected_files':7,'spatial_resolution_m':1000,'temporal_interval_years':5,'class_mapping':mapping,'class_mapping_verified':True,'class_mapping_source':'Original Data description.docx classification table','documentation_sha256':DOCUMENT_SHA,'nodata':-128,'nodata_interpretation':'unknown or unmapped; not confirmed non-forest','license':'CC-BY-NC-4.0','license_source':'https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a','area_method':'native equal-area pixel determinant; no cross-year index alignment','cross_year_grids_identical':False,'status':'VERIFIED'}
    for name in ['D1_cvp_semantics.yaml','D1_class_mapping.yaml']:(META/name).write_text(yaml.safe_dump(semantics,allow_unicode=True,sort_keys=False),encoding='utf-8')
    save_json(META/'D1_cvp_source_evidence.json',{'archives':archive_evidence,'documentation_path':str(doc),'documentation_sha256':DOCUMENT_SHA,'classification_tables':tables,'visual_render_status':'UNAVAILABLE_BUNDLED_LIBREOFFICE_MISSING','structural_docx_read':'PASS','license':'CC-BY-NC-4.0','license_page_resource_id':'672d67777e28174998e6324a'})
    manifest=[{'dataset':'D1','product_version':'CVP_v1_1km','year':x['year'],'filename':x['filename'],'path':x['path'],'expected_bytes':x['bytes'],'checksum':'sha256:'+x['sha256'],'required':True,'source_mode':'verified_local_reuse','status':'SAMPLE_VERIFIED'} for x in rows]
    save_json(META/'D1_files.json',manifest)
    registry=yaml.safe_load((ROOT/'configs/dataset_registry.yaml').read_text(encoding='utf-8'))
    if registry['D1'].get('product_version')!='CVP_v1_1km':
        registry['D1_legacy']={**registry['D1'],'active':False,'status':'DEPRECATED','use_for_scientific_analysis':False,'reason':'CLASS_MAPPING_UNVERIFIED'}
    registry['D1']={'name':'CVP planted/natural forest maps','product':'CVP_v1_1km','product_version':'CVP_v1_1km','priority':'P0','years':[1990,2020],'expected_years':YEARS,'expected_files':7,'spatial_resolution_m':1000,'temporal_interval_years':5,'doi':semantics['doi'],'source':semantics['license_source'],'source_mode':'verified_local_reuse','output':'forest_type_cvp','active':True,'license':'CC-BY-NC-4.0'}
    for path in [ROOT/'configs/dataset_registry.yaml',META/'dataset_registry.yaml']:path.write_text(yaml.safe_dump(registry,allow_unicode=True,sort_keys=False),encoding='utf-8')
    status('D1','COMPLETE_VERIFIED',product_version='CVP_v1_1km',verified_years=YEARS,scope='Seven native five-year CVP snapshots only; no annual identity reconstruction',semantic_validation='VERIFIED')
    report=f'''# D1 正式迁移报告

更新：{now()}。旧 D1 的 31 个年度归档及原始侧车不修改、不删除，原数据仅以 D1_legacy/DEPRECATED 保留，原因 CLASS_MAPPING_UNVERIFIED，不再进入 active D1 统计或自动下载。

新 D1 为 CVP v1.0 的公开 1 km 产品，七期原始栅格全部重新读取，SHA-256 与历史记录一致。两个 ZIP 的 SHA-256 与给定值一致，ZIP 全成员 CRC 通过。原说明文档 SHA-256 为 `{DOCUMENT_SHA}`，重新读取的分类表明确 2=天然林、33=人工林。NoData=-128 保留为未知/未映射，不能解释为已确认非森林。

原生七期文件按原字节复制复用至 `data/raw/forest_type_cvp/`；不联网重复下载，不更改原项目文件。面积按原生等面积投影像元行列式计算。逐年 SHA、CRS、Affine、Bounds、尺寸、类别计数与面积见 `D1_cvp_inventory.csv`。1990—2010 为 4815×4045，2015 为 7466×4812，2020 为 6545×4276；不同原点和范围不能按数组索引堆叠比较。

[官方发布页](https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a)标注 CC BY-NC 4.0；本轮仅本地处理，不上传 CVP 原始数据或私有云资产。文档段落与表格通过原 DOCX/OOXML 核验；捆绑运行时缺少 LibreOffice，页面渲染未完成，未声称做过视觉验证。

旧阶段报告与元数据完整快照位于 `reports/history/stage1a_ee594c2/` 和 `data/metadata/history/stage1a_ee594c2/`。历史七期森林并集后续只用于下载规划，不生成虚假逐年身份。
'''
    (REPORT/'d1_migration_report.md').write_text(report,encoding='utf-8');log('CVP_MIGRATION_VERIFIED',files=7,archive_hashes_match=True,documentation_hash_match=True,class_mapping=mapping)

if __name__=='__main__':run()
