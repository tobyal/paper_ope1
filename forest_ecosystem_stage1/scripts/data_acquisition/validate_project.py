"""Integrity checks are separate from scoped manifest coverage and semantics."""
import argparse,collections,hashlib,json
from common import *
from catalog import proofs

def run(manifest=None,include_legacy=False):
    items=proofs(not include_legacy);rows=[];failures=[]
    for item in items:
        path=Path(item['path']);algorithms={'sha256':hashlib.sha256()};published=item.get('checksum')
        if published:
            algorithm,expected=published.split(':',1);algorithms.setdefault(algorithm,hashlib.new(algorithm))
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(8*1024**2),b''):
                for digest in algorithms.values():digest.update(block)
        errors=[]
        if algorithms['sha256'].hexdigest()!=item['sha256']:errors.append('SHA256_MISMATCH')
        if published and algorithms[algorithm].hexdigest()!=expected.lower():errors.append('PUBLISHER_CHECKSUM_MISMATCH')
        row={'dataset_id':item['dataset'],'path':str(path),'sha256':algorithms['sha256'].hexdigest(),'actual_bytes':path.stat().st_size,'integrity':'PASS' if not errors else 'FAIL','errors':errors};rows.append(row);failures.extend(errors)
    mapping=yaml.safe_load((META/'D1_cvp_semantics.yaml').read_text(encoding='utf-8'))
    required=json.loads((META/'D1_files.json').read_text(encoding='utf-8'))
    acquired={x['path']:x for x in rows if x['dataset_id']=='D1'}
    for expected in required:
        actual=acquired.get(expected['path'])
        if actual is None or actual['sha256']!=expected['checksum'].split(':',1)[1]:failures.append('CVP_MANIFEST_MEMBER_MISSING_OR_CHANGED')
    if mapping.get('class_mapping')!={2:'Natural forest',33:'Planted forest'} or not mapping.get('class_mapping_verified'):failures.append('CVP_SEMANTICS_NOT_VERIFIED')
    coverage=None
    if manifest:
        from coverage_validation import validate_manifest
        coverage=validate_manifest(Path(manifest),verify_hashes=False)
    result={'checked_utc':now(),'file_integrity':'PASS' if not failures else 'FAIL','files':rows,'failures':failures,'D1_semantics':mapping['status'],'D1_expected_years':mapping['expected_years'],'manifest_coverage':coverage,'counts_are_not_completeness_criteria':True,'legacy_in_active_statistics':False}
    save_json(REPORT/'project_validation.json',result)
    lines=['# 数据质量报告 — Stage 1B','',f"重新计算 {len(rows)} 个文件的 SHA-256 与可用发布方校验和；失败项 {len(failures)}。",'', '文件完整性与连续覆盖分开核验，预期集合来自 manifest，不使用固定 pilot 文件数。CVP 类别由原始说明确认，旧 D1 不参与 active 语义与完成率。','', '连续日期、变量、空间和自然缺测见 continuous_pilot_coverage.csv 与相应质量记录。当前没有将缺失值填零或进行生态学推断。']
    (REPORT/'data_quality_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');log('PROJECT_INTEGRITY_AUDIT',files=len(rows),failures=len(failures),legacy_included=include_legacy)
    if failures:raise SystemExit(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--manifest');parser.add_argument('--include-legacy',action='store_true');args=parser.parse_args();run(args.manifest,args.include_legacy)
