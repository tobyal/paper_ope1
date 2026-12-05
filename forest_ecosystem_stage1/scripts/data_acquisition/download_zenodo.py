"""Verified Zenodo archives/NetCDF; forest 2020 must pass before annual expansion."""
import argparse,json,subprocess
from concurrent.futures import ThreadPoolExecutor,as_completed
from common import *

def validate(item):
    path=Path(item['path']);proof=download(item)
    if proof.get('status')=='SAMPLE_VERIFIED' and proof.get('checksum')==item.get('checksum'):
        if (path.suffix.lower()=='.7z' and proof.get('archive_integrity')=='PASS') or proof.get('netcdf'):
            return proof
    if path.suffix.lower()=='.7z':
        members=archive_listing(path)
        test=REPORT/(path.name+'.integrity.log')
        with test.open('w',encoding='utf-8') as stream:subprocess.run([CFG['seven_zip'],'t',str(path)],stdout=stream,stderr=subprocess.STDOUT,check=True)
        proof.update(archive_integrity='PASS',archive_members=len(members),uncompressed_bytes=sum(int(x.get('Size') or 0) for x in members),content_validation='CRC of all archive members; class definitions pending documentation')
    else:
        from verify_downloads import netcdf_info
        proof['netcdf']=netcdf_info(path)
    proof['status']='SAMPLE_VERIFIED';save_json(path.with_suffix(path.suffix+'.verified.json'),proof);ledger(proof);return proof

def run(dataset,mode='pilot'):
    rows=[x for x in json.loads((META/f'{dataset}_files.json').read_text(encoding='utf-8')) if x['required']]
    if dataset=='D1':
        first=next(x for x in rows if x['year']==2020);result=validate(first);save_json(REPORT/'D1_2020_validation.json',result);status(dataset,'SAMPLE_VERIFIED',verified_years=[2020],class_codes_status='PENDING_AUTHORITATIVE_DOCUMENTATION')
        if mode=='pilot':return result
        total=sum(int(x['expected_bytes']) for x in rows);ensure_space(first['path'],total)
        if total>CFG['pilot_storage_budget_gib']*1024**3:raise OSError('Annual forest archives exceed configured acquisition storage budget')
        done=[2020];errors=[]
        with ThreadPoolExecutor(max_workers=CFG['workers']) as pool:
            futures={pool.submit(validate,item):item for item in sorted(rows,key=lambda x:x['year']) if item['year']!=2020}
            for future in as_completed(futures):
                item=futures[future]
                try:
                    future.result();done.append(item['year'])
                except Exception as e:errors.append({'year':item['year'],'error':safe_error(e)})
                status(dataset,'PARTIAL_DOWNLOADED',verified_years=sorted(done),remaining_years=[y for y in range(1990,2021) if y not in done],class_codes_status='CLASS_MAPPING_PENDING',errors=errors)
        if errors:return status(dataset,'PARTIAL_DOWNLOADED',verified_years=sorted(done),errors=errors,archive_download_complete=False,class_codes_status='CLASS_MAPPING_PENDING')
        mapping=yaml.safe_load((META/'D1_class_mapping.yaml').read_text(encoding='utf-8')) if (META/'D1_class_mapping.yaml').exists() else {}
        status(dataset,'COMPLETE_VERIFIED' if mapping.get('class_mapping_verified') else 'PARTIAL_DOWNLOADED',verified_years=list(range(1990,2021)),archive_download_complete=True,class_codes_status='VERIFIED' if mapping.get('class_mapping_verified') else 'CLASS_MAPPING_PENDING',scope='31 published compressed annual archives; semantic validation is separate')
    else:
        ensure_space(rows[0]['path'],sum(int(x['expected_bytes']) for x in rows))
        done=[]
        for item in rows:
            validate(item);done.append(item['year']);status(dataset,'PARTIAL_DOWNLOADED',verified_years=sorted(done),remaining_years=[y for y in [2018,2019,2020] if y not in done])
        status(dataset,'COMPLETE_VERIFIED',verified_years=sorted(x['year'] for x in rows),scope='All three requested annual NetCDF files; actual time coordinates govern partial 2018 coverage')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',choices=['D1','D10'],required=True);p.add_argument('--mode',choices=['pilot','full'],default='pilot');a=p.parse_args()
    try:run(a.dataset,a.mode)
    except Exception as e:status(a.dataset,'NETWORK_BLOCKED' if isinstance(e,requests.RequestException) else 'VALIDATION_FAILED',error=safe_error(e));raise
