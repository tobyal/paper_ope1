"""Recheck official D5 conditions and bounded data-body access from the server."""
from pathlib import Path
import hashlib,json,re,time
import requests
ROOT=Path(__file__).resolve().parents[1]
META=ROOT/'data/metadata';OUT=META/'final_dataset_v1';OUT.mkdir(parents=True,exist_ok=True)

def main():
    session=requests.Session();session.trust_env=False
    session.proxies={'http':'http://127.0.0.1:17892','https':'http://127.0.0.1:17892'}
    url='https://api.figshare.com/v2/articles/24464170/versions/5'
    r=session.get(url,timeout=(15,60));r.raise_for_status();record=r.json()
    if record.get('id')!=24464170 or record.get('version')!=5:raise ValueError('Wrong official record')
    (OUT/'D5_official_version5_recheck.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
    folders=re.findall(r'https://drive.google.com/[^\s"<>]+',record['description'])
    folder=session.get(folders[0],timeout=(15,60));folder.raise_for_status()
    (OUT/'D5_official_folder_recheck.html').write_text(folder.text)
    license=record.get('license')
    decision={'dataset':'D5','candidate':'CAFA V4.0 / Figshare record version 5','official_api':url,
              'official_record_license':license,'official_folder':folders[0],
              'representative_v2_and_v4_preserved':True,'mixed_versions':False,
              'scope':'sensitivity control only; retrospective estimates can use future observations',
              'official_api_sha256':hashlib.sha256(r.content).hexdigest(),
              'official_folder_sha256':hashlib.sha256(folder.content).hexdigest(),
              'access_checked_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    # A public download is not an explicit license. Unknown or missing license is
    # a final NOT_ADOPTED decision for v1, as authorized by the Stage 1C protocol.
    if not license or str(license.get('name') or '').lower() in ['', 'unknown', 'not specified', 'unspecified']:
        decision.update(status='NOT_ADOPTED',reason='V4 record has no explicit research reuse license; public annual folder access alone does not establish conditions. V2 license not transferred to V4.')
    else:
        decision.update(status='REVIEW_EXPLICIT_LICENSE',reason='Explicit license detected; semantic and citation review required before adoption')
    (OUT/'D5_final_decision.json').write_text(json.dumps(decision,ensure_ascii=False,indent=2))
    text='# D5 final version decision\n\n'+decision['status']+'\n\n'+decision['reason']+'\n\nOfficial metadata license: '+json.dumps(license)+'\n\nSource: '+url+'\n\nExisting V2 and V4 representative files are retained. They are not mixed into the final dataset.\n'
    (ROOT/'reports/D5_stage1c_final_decision.md').write_text(text)
    print(json.dumps(decision),flush=True)
    checks=[]
    rows=json.loads((META/'D5_v4_annual_accessibility.json').read_text())
    target='https://drive.usercontent.google.com/download?id='+rows[0]['file_id']+'&export=download&confirm=t'
    for label,u in [('Google_Drive_actual_TIFF',target)]:
        with session.get(u,headers={'Range':'bytes=0-1023'},timeout=(15,60),stream=True) as response:
            body=next(response.iter_content(1024),b'');checks.append({'source':label,'http_status':response.status_code,
                'content_range':response.headers.get('Content-Range'),'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),
                'tiff_magic':body[:4].hex(),'pass':response.status_code==206 and body[:4] in [b'II*\x00',b'II+\x00',b'MM\x00*']})
            (META/'server_migration/google_drive_tiff_header.bin').write_bytes(body)
    (META/'server_migration/additional_platform_downloads.json').write_text(json.dumps(checks,indent=2));print(json.dumps(checks),flush=True)

if __name__=='__main__':main()
