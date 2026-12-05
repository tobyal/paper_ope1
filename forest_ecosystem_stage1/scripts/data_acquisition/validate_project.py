"""Read-only final integrity audit of acquired files and required deliverables."""
import argparse,collections,hashlib,json
from common import *


def run(require_annual_archives=False):
    rows=[];failures=[]
    for sidecar in sorted(RAW.rglob('*.verified.json')):
        proof=json.loads(sidecar.read_text(encoding='utf-8'))
        if proof.get('status')!='SAMPLE_VERIFIED':
            continue
        path=Path(proof['path'])
        algorithms={'sha256':hashlib.sha256()}
        publisher=proof.get('checksum')
        if publisher:
            algorithm,expected=publisher.split(':',1)
            algorithms.setdefault(algorithm,hashlib.new(algorithm))
        errors=[]
        if not path.resolve().is_relative_to(RAW.resolve()):errors.append('path outside new raw directory')
        if not path.exists():errors.append('file missing')
        else:
            if path.stat().st_size!=proof['actual_bytes']:errors.append('size differs from proof')
            with path.open('rb') as stream:
                for block in iter(lambda:stream.read(8*1024**2),b''):
                    for hasher in algorithms.values():hasher.update(block)
            if algorithms['sha256'].hexdigest()!=proof['sha256']:errors.append('SHA-256 mismatch')
            if publisher and algorithms[algorithm].hexdigest().lower()!=expected.lower():errors.append('publisher checksum mismatch')
        if path.suffix=='.7z':
            integrity=REPORT/(path.name+'.integrity.log')
            if proof.get('archive_integrity')!='PASS' or not integrity.exists() or 'Everything is Ok' not in integrity.read_text(encoding='utf-8',errors='replace'):
                errors.append('archive CRC evidence missing')
        elif not any(k in proof for k in ['raster','netcdf','format_validation']):errors.append('format metadata missing')
        rows.append({'dataset':proof['dataset'],'filename':path.name,'path':str(path),'bytes':proof['actual_bytes'],'sha256':algorithms['sha256'].hexdigest(),'publisher_checksum_recomputed':bool(publisher),'integrity_pass':not errors,'errors':errors})
        failures.extend({'file':path.name,'error':e} for e in errors)
    counts=collections.Counter(x['dataset'] for x in rows if x['integrity_pass'])
    expected_pilots={'D2':1,'D3':24,'D4':8,'D5':1,'D6':4,'D7':1,'D8':8,'D9':2,'D10':3}
    if require_annual_archives:expected_pilots['D1']=31
    for key,count in expected_pilots.items():
        if counts[key]!=count:failures.append({'dataset':key,'error':f'expected {count} verified source/window files, found {counts[key]}'})
    mapping=yaml.safe_load((META/'D1_class_mapping.yaml').read_text(encoding='utf-8'))
    if mapping['class_mapping_verified'] is False and any(x is not None for x in mapping['class_mapping'].values()):failures.append({'dataset':'D1','error':'unverified class meaning assigned'})
    for key in ['D2','D6']:
        summary=json.loads((REPORT/f'{key}_pilot_validation.json').read_text(encoding='utf-8'))
        for proof in summary['files']:
            current=json.loads(Path(proof['path']).with_suffix('.tif.verified.json').read_text(encoding='utf-8'))
            if proof['sha256']!=current['sha256']:failures.append({'dataset':key,'error':'pilot summary SHA differs from final sidecar'})
    required=['reports/data_acquisition_report.md','reports/data_availability.csv','reports/data_storage_estimate.md','data/metadata/dataset_registry.yaml','data/metadata/download_manifest.jsonl','data/metadata/file_inventory.csv','logs/data_acquisition.log']
    for name in required:
        if not (ROOT/name).is_file() or (ROOT/name).stat().st_size==0:failures.append({'file':name,'error':'required deliverable missing or empty'})
    # Validate every persisted JSONL record, including recovered failures and retries.
    line_counts={}
    for name in ['data/metadata/download_manifest.jsonl','logs/data_acquisition.log']:
        total=0
        with process_lock((ROOT/name).parent/'.append.lock'):
            lines=(ROOT/name).read_text(encoding='utf-8').splitlines()
        for line in lines:
            json.loads(line);total+=1
        line_counts[name]=total
    result={'checked_utc':now(),'scope':'Existing complete files only; publisher checksums recomputed, archive CRC evidence retained','files':rows,'counts':dict(counts),'failures':failures,'all_integrity_checks_passed':not failures,'line_counts':line_counts,'d1_class_mapping_verified':mapping['class_mapping_verified'],'d1_class_mapping_status':mapping['status'],'full_national_processing_ready':False}
    save_json(REPORT/'project_validation.json',result)
    lines=['# 数据质量与交付核验','',f"核验时间（UTC）：{result['checked_utc']}。仅检查真实已完成文件，不将计划任务或 .part 文件计为数据。",'',f"源文件/原生窗口：{len(rows)}；SHA-256 及发布方校验和重新计算；错误项：{len(failures)}。",'','|数据|已核验文件数|','|---|---:|']
    lines += [f'|{key}|{counts[key]}|' for key in REGISTRY]
    lines += ['','逐文件证据见 `project_validation.json`；压缩包全成员 CRC 证据见 `PF_*.7z.integrity.log`。该核验不将每个年度压缩包误称为所有内部栅格均已完成语义检查。','', '2020 年 D1 的 3,516 个栅格头见 `data/metadata/D1_2020_native_tile_inventory.csv`，原始类别仍为待定；不生成 PF/NF 掩膜。','', '原生像元与质量字段见 `native_sample_quality.csv`、`gee_native_value_crosscheck.json`；SIF 原生时间和缺失覆盖见 `sif_native_coverage.csv`。CAFA 2019 V2.0 的年龄定义可用，但其他指定年度 V2.0 未取得。','', '数据版本、单位、scale、offset、NoData、分类来源与许可情况见 `docs/product_semantics.md`、`data/metadata/variable_registry.yaml`、原始源元数据及逐文件侧车。','', '**全国 D1—D4 数据处理尚未就绪。** 文件完整性通过不消除 D1 类别语义缺口，也不把 D2/D3/D4 的小样本扩充为完整时空数据。']
    if failures:lines += ['', '未通过项：',*['- '+json.dumps(x,ensure_ascii=False) for x in failures]]
    (REPORT/'data_quality_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    log('PROJECT_INTEGRITY_AUDIT',files=len(rows),failures=len(failures),verified_counts=dict(counts))
    if failures:raise SystemExit(1)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--require-annual-archives',action='store_true');args=parser.parse_args();run(args.require_annual_archives)
