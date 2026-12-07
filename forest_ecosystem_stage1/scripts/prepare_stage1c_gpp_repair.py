"""Freeze a uniform same-product repair proposal from actual distribution evidence."""
import datetime as dt,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import ee,numpy as np
from common import ROOT,META,REPORT,save_json,hash_file
from native_quality_control import gpp,QC_SHA
from server_gee import initialize

def main():
    audit=ROOT/'data/processed/final_research_dataset_v1/quality_control/gpp_source_audit'
    report=json.loads((REPORT/'stage1c_gpp_GEE_distribution_check.json').read_text());controls=[]
    if report['status']!='COMPLETE':raise ValueError('Distribution investigation incomplete')
    for row in report['results']:
        if row['date'][:4]=='2014':continue
        label=row['region']+'_'+row['date'];pc=dict(np.load(audit/(label+'.npz')));gee=dict(np.load(audit/(label+'_gee.npz')))
        pv,pm,_=gpp(pc);gv,gm,_=gpp(gee)
        if not np.array_equal(pm,gm) or not np.allclose(pv,gv,rtol=0,atol=0,equal_nan=True):raise ValueError('Control-year valid masks or scaled GPP differ')
        controls.append({'region':row['region'],'date':row['date'],'strict_QA_valid_masks_identical':True,'scaled_GPP_equal_on_valid_support':True,
                         'raw_fill_differences_not_silently_changed':True,'PC_raw_sha256':hash_file(audit/(label+'.npz')),'GEE_raw_sha256':hash_file(audit/(label+'_gee.npz'))})
    initialize();collection=ee.ImageCollection('MODIS/061/MOD17A2HGF').filterDate('2014-01-01','2015-01-01').sort('system:time_start')
    def metadata(value):
        image=ee.Image(value)
        return ee.Dictionary({'image_id':image.id(),'system_index':image.get('system:index'),'time_start':image.get('system:time_start'),
          'date':ee.Date(image.get('system:time_start')).format('YYYY-MM-dd'),'projection':image.select('Gpp').projection(),
          'properties':image.toDictionary(image.propertyNames())})
    actual=collection.toList(100).map(metadata).getInfo();expected=[str(dt.date(2014,1,1)+dt.timedelta(days=d)) for d in range(0,365,8)]
    if [r['date'] for r in actual]!=expected:raise ValueError('Official GEE 2014 calendar differs from expected 46 starts')
    result={'status':'PREPARED_PENDING_QUOTA_READING_AND_IMPLEMENTATION','source_product':'MOD17A2HGF.061','replacement_collection':'MODIS/061/MOD17A2HGF',
      'repair_scope':'All 46 composites and all frozen acquisition forest groups in calendar year 2014, uniformly; no per-pixel or per-region cherry picking.',
      'selection_reason':'Verified same-product distribution differences in the existing 2014 source gap investigation; not ecological response effects.',
      'strict_QA_sha256':QC_SHA,'QA_unchanged':True,'control_windows':controls,'official_2014_image_calendar':actual,
      'NASA_original_HDF_same_batch_comparison':'BLOCKED_EARTHDATA_AUTH_REQUIRED','exact_producer_batch_equivalence':False,
      'attribution_limit':'Do not claim a specific COG conversion defect. This is an explicitly versioned official-distribution repair with provenance, not a fabricated correction.',
      'native_geometry_policy':'Export exact GEE native lattice; before use, validate correspondence and quantify coordinate representation differences against PC native footprints.',
      'national_data_downloads_started':False,'national_source_repair_applied':False,
      'usage_gate':'Cloud Monitoring returned insufficient scopes; requested current monthly usage from user. No new GEE national repair queue until usage is verified.',
      'diagnostic_report_sha256':hash_file(REPORT/'stage1c_gpp_GEE_distribution_check.json')}
    save_json(META/'final_dataset_v1/D4_source_repair_preparation.json',result)
    (REPORT/'stage1c_gpp_source_repair.md').write_text('# 2014 GPP 同版本来源修复准备\n\n状态：PREPARED_PENDING_QUOTA_READING_AND_IMPLEMENTATION。全国替换尚未应用。\n\n'+
      f'核对的 10 个 2013/2015 对照窗口，在原有严格 QA 下有效掩码及有效值完全一致；部分原始数组因填充值表达不同而非逐元素相同。2014 年 10 个窗口存在数值／QA 差异，GEE 有有效支持。实际 GEE 历史集合返回完整 46 个 2014 年合成起点及公开影像身份，证据保存在 D4_source_repair_preparation.json。\n\n'+
      '拟对完整 2014 年统一采用同一官方 GEE MOD17A2HGF.061 分发，不按有效值择取像元或区域，不放宽 QA。不以网页摘要的时间可用性描述替代实际历史集合查询结果。NASA 原 HDF 同批次核对仍受 Earthdata 授权限制，因此不能断言具体转换缺陷。\n\n'+
      'GEE 计算配额待核实；生态主流程将 2014 标为尚未处理，保留其他年份及全部气象数据。后续须完成原生几何一致性门槛、可追溯的修复实现和全国质量审计后才可接入正式表。\n',encoding='utf-8')
    print('GPP_REPAIR_PREPARED',len(controls),'controls',len(actual),'actual_historical_images',flush=True)

if __name__=='__main__':main()
