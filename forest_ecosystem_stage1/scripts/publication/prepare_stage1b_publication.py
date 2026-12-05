"""Copy an explicitly selected, audited snapshot into an existing clean checkout.

Does not stage, commit, push, delete, traverse raw-data junctions, or read auth files.
"""
import argparse,datetime,hashlib,json,re,shutil,subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

SOURCE=Path(__file__).resolve().parents[2]
MANIFEST='reports/stage1b_git_publication_manifest.json'
FOLDERS=['scripts','tests','configs','docs','reports','logs','data/metadata']
EXTENSIONS={'.py','.md','.yaml','.yml','.json','.jsonl','.csv','.xml','.log','.png'}
ROOT_FILES={'.gitignore','.gitattributes','README.md','requirements-stage1.txt','requirements-stage1b.txt','requirements-stage1b-plots.txt'}
PATTERNS={
    'private_key':rb'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----',
    'github_token':rb'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})',
    'hf_token':rb'hf_[A-Za-z0-9]{30,}',
    'google_access_token':rb'ya29\.[A-Za-z0-9_-]{25,}',
    'bearer_token':rb'(?i)Authorization\s*[:=]\s*["\x27]?(?:Bearer|token)\s+[A-Za-z0-9_.-]{20,}',
    'url_credentials':rb'https?://[^\s/@:\x22\x27]+:[^\s/@\x22\x27]+@',
    'signed_url_secret':rb'(?i)[?&](?:sig|token|access_token|refresh_token|client_secret|X-Amz-Signature|X-Goog-Signature)=[A-Za-z0-9%+/_=-]{16,}',
    'literal_secret':rb'(?i)["\x27](?:access_token|refresh_token|client_secret|private_key|password)["\x27]\s*:\s*["\x27][A-Za-z0-9_./+=-]{20,}["\x27]',
    'oauth_credentials':rb'"type"\s*:\s*"(?:authorized_user|service_account)"',
}
FORBIDDEN_NAMES={'credentials','credentials.json','token.json','token.pickle','.env'}

def sha(data):return hashlib.sha256(data).hexdigest()
def git(checkout,*args):return subprocess.check_output(['git','-C',str(checkout),*args]).decode('utf-8').strip()

def run(checkout):
    checkout=checkout.resolve()
    assert git(checkout,'rev-parse','--show-toplevel').replace('\\','/').lower()==checkout.as_posix().lower()
    assert git(checkout,'remote','get-url','origin')=='https://github.com/tobyal/paper_ope1.git'
    assert not git(checkout,'status','--porcelain'),'Publication checkout has unreviewed changes'
    assert git(checkout,'rev-parse','HEAD')==git(checkout,'rev-parse','origin/main'),'Fetch and review the latest main branch first'
    selected=[];excluded=[];findings=[]
    for folder in FOLDERS:
        for path in (SOURCE/folder).rglob('*'):
            if not path.is_file():continue
            name=path.relative_to(SOURCE).as_posix()
            if name==MANIFEST:continue
            allowed=path.suffix.lower() in EXTENSIONS or path.name.endswith('.archive_listing.txt')
            if not allowed or any(x in {'__pycache__','internal'} for x in path.relative_to(SOURCE).parts):excluded.append(name);continue
            selected.append(path)
    selected.extend(SOURCE/name for name in ROOT_FILES)
    records=[]
    for path in sorted(set(selected)):
        name=path.relative_to(SOURCE).as_posix()
        assert path.is_file() and not path.is_symlink(),name
        assert not any(p.is_symlink() or p.is_junction() for p in [path.parent,*path.parents] if p.is_relative_to(SOURCE)),name
        assert path.name.lower() not in FORBIDDEN_NAMES and not path.name.lower().startswith(('id_rsa','id_ed25519','client_secret','service-account','service_account')),name
        data=path.read_bytes();assert len(data)<50*1024**2,name
        if path.suffix!='.png':
            for kind,pattern in PATTERNS.items():
                if re.search(pattern,data):findings.append(dict(path=name,kind=kind))
        records.append(dict(path=name,bytes=len(data),sha256=sha(data)))
    if findings:raise RuntimeError('Publication scan needs review (values withheld): '+json.dumps(findings))
    suite=ET.parse(SOURCE/'reports/tests_stage1b_revised.xml').getroot().find('testsuite').attrib
    assert suite['tests']=='38' and all(suite[k]=='0' for k in ['failures','errors','skipped'])
    revision=json.loads((SOURCE/'data/metadata/processing_scientific_revision.json').read_text(encoding='utf-8'))
    for name,digest in revision['scientific_files'].items():assert sha((SOURCE/'scripts/data_acquisition'/name).read_bytes())==digest,name
    status=json.loads((SOURCE/'reports/stage1b_revised_status.json').read_text(encoding='utf-8'));assert status['verdict']=='STAGE_1B_REVISED_PASS'
    inventory=dict(repository='https://github.com/tobyal/paper_ope1',base_commit=git(checkout,'rev-parse','HEAD'),created_at_Asia_Shanghai=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),scope='Stage 1B Revised code, inventories, provenance, reports, figures and logs',tests={k:int(suite[k]) for k in ['tests','failures','errors','skipped']},scientific_fingerprint_verified=True,credential_pattern_scan='PASS',raw_or_auth_files_selected=False,bytes=sum(r['bytes'] for r in records),files=records,excluded_selected_tree_files=sorted(excluded),excluded_entire_trees=['data/raw','data/cache','data/processed','.venv*','.ssh','.config/earthengine'],note='Inventory excludes itself. No local source data are moved or deleted. Historical repository files not selected here are retained.')
    path=SOURCE/MANIFEST;path.write_text(json.dumps(inventory,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    destination=checkout/'forest_ecosystem_stage1'
    for record in records+[dict(path=MANIFEST,sha256=sha(path.read_bytes()))]:
        source=SOURCE/record['path'];target=destination/record['path']
        assert target.resolve().is_relative_to(destination.resolve())
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
        assert sha(target.read_bytes())==record['sha256']
    print(json.dumps(dict(selected_files=len(records)+1,selected_bytes=inventory['bytes'],credential_pattern_scan='PASS',scientific_fingerprint_verified=True,publication_checkout=str(checkout))))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--checkout',type=Path,required=True);args=parser.parse_args();run(args.checkout)
