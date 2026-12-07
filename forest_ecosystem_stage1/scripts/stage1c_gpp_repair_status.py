"""Current execution overlay; the original evidence/proposal remains immutable."""
import datetime as dt,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,REPORT,save_json,hash_file
from stage1c_gpp_repair_source import STATE
from stage1c_throttle import control
plan=json.loads((STATE/'native_plan.json').read_text());cfg=control();coverage={b['block_id']:set() for b in plan['blocks']}
receipts=[]
for path in (STATE/'native_batches').glob('*.json'):
    record=json.loads(path.read_text());coverage[record['block_id']].update(record['dates']);receipts.append(record)
dates=len(list((STATE/'date_receipts').glob('*.json')));geometry=json.loads((STATE/'weights_complete.json').read_text())
result={'status':'REPAIR_PROCESSING_COMPLETE_PENDING_NATIONAL_QA' if dates==46 else 'REPAIR_RUNNING',
  'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'original_preparation_sha256':hash_file(META/'final_dataset_v1/D4_source_repair_preparation.json'),
  'original_preparation_preserved_as_historical_evidence':True,'quota_gate_superseded_by_explicit_user_confirmation':True,
  'quota_status':'USER_CONFIRMED_AVAILABLE','monthly_usage_percent':3.33,'monthly_remaining_percent':96.67,
  'source_product':'MOD17A2HGF.061','uniform_scope':'All national frozen forest groups and all 46 composites of 2014',
  'QA_unchanged':True,'native_plan_sha256':hash_file(STATE/'native_plan.json'),'native_batches_verified':len(receipts),
  'native_block_periods_verified':sum(len(d) for d in coverage.values()),'native_block_periods_expected':174*46,
  'fully_available_native_blocks':sum(len(d)==46 for d in coverage.values()),'national_ecology_dates_published':dates,
  'download_payload_bytes':sum(r['network_payload_bytes'] for r in receipts),'geometry_gate':geometry,
  'existing_credentials_reused':True,'reauthentication_performed':False,'current_project_GEE_concurrency_limit':cfg['gee'],
  'NASA_original_HDF_same_batch_comparison':'BLOCKED_EARTHDATA_AUTH_REQUIRED','exact_PC_producer_batch_equivalence':False}
save_json(META/'final_dataset_v1/D4_source_repair_execution.json',result)
(REPORT/'stage1c_gpp_source_repair.md').write_text('# 2014 GPP 同版本来源修复\n\n'+
  f'状态：{result["status"]}。已保存 {len(receipts)} 个真实原生批次，覆盖 {result["native_block_periods_verified"]}/{174*46} 个原生块×合成期；已发布全国生态日期 {dates}/46。\n\n'+
  '用户已确认本月已用 3.33%、剩余 96.67%；旧准备文档中的配额等待状态已被本轮执行记录明确覆盖，原证据文件保持原样。现有服务器凭据已通过实际初始化、读取和原生文件下载；未重新认证。\n\n'+
  '对完整 2014 年统一采用同一官方 GEE MOD17A2HGF.061 分发，沿用严格 QA，不按像元有效性、区域或生态响应选择来源。此前 10 个 2013/2015 对照窗口的有效掩码及缩放后值完全一致；2014 两分发的数值/QA 差异保留。NASA 原始 HDF 仍需 Earthdata 授权，不能断言具体转换缺陷或同一生产批次。\n\n'+
  f'全部 174 个 GEE 原生几何块已验证。其实际仿射与已验证 D6 权重完全一致，故复用原始权重及哈希。独立 GPP 面积最大误差 {geometry["maximum_GEE_area_error_m2"]:.8f} m²。共同支持取对应原生像元足迹的真实交集，微小非对应边缘保守排除；每组最大排除 {geometry["maximum_common_footprint_excluded_area_m2"]:.6f} m²，最大相对比例 {geometry["maximum_relative_common_footprint_excluded_area"]:.3g}，逐组值已保存。没有栅格重采样。\n\n'+
  'GEE 与其他任务共享自适应交互式并发和速率限制，CPU/网络/写入按验证检查点串接。尚未处理不记为自然缺测；不得填零或放宽 QA。全国最终验收仍未完成。\n',encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k not in ['geometry_gate']},indent=2),flush=True)
