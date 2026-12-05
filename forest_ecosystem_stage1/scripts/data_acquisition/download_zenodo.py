"""Verified D10 NetCDF reuse/download. Deprecated forest archives are never downloaded."""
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
    if dataset!='D10':raise ValueError('Zenodo executor is restricted to D10; D1 is local CVP and D1_legacy is deprecated')
    rows=[x for x in json.loads((META/'D10_files.json').read_text(encoding='utf-8')) if x['required']]
    ensure_space(rows[0]['path'],sum(int(x['expected_bytes']) for x in rows))
    done=[]
    for item in rows:
        validate(item);done.append(item['year'])
    return status(dataset,'COMPLETE_VERIFIED',verified_years=sorted(done),scope='Three original SIF annual files; 2018 begins May 1')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',choices=['D10'],required=True);p.add_argument('--mode',choices=['pilot','full'],default='pilot');a=p.parse_args()
    try:run(a.dataset,a.mode)
    except Exception as e:status(a.dataset,'NETWORK_BLOCKED' if isinstance(e,requests.RequestException) else 'VALIDATION_FAILED',error=safe_error(e));raise
