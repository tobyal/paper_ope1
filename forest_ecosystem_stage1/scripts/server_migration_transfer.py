"""SSH transfer of an explicit SHA-256 inventory, with per-file resume by hash.

Never reads credential files and never includes the deprecated D1 directory.
The remote tree remains MIGRATION_INCOMPLETE until the final hash audit.
"""
from pathlib import Path
import hashlib, json, subprocess, tarfile, time

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / 'data/metadata/server_migration'
REMOTE = '/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1'
HOST = 'ubuntuA6000'
REMOTE_AUDIT = '''import pathlib,json,hashlib,sys
root=pathlib.Path(sys.argv[1]).resolve()
inv=json.loads((root/'data/metadata/server_migration/inventory.json').read_text())
good=[];needed=[];bad=[]
for r in inv['records']:
 p=(root/r['relative_path']).resolve()
 if not p.is_relative_to(root):raise ValueError('Path escapes root')
 if p.is_file() and p.stat().st_size==r['bytes']:
  h=hashlib.sha256()
  with p.open('rb') as f:
   for b in iter(lambda:f.read(8*1024**2),b''):h.update(b)
  if h.hexdigest()==r['sha256']:good.append(r['relative_path']);continue
 needed.append(r['relative_path'])
result={'verified_files':len(good),'verified_bytes':sum(r['bytes'] for r in inv['records'] if r['relative_path'] in set(good)), 'needed':needed, 'inventory_sha256':hashlib.sha256((root/'data/metadata/server_migration/inventory.json').read_bytes()).hexdigest()}
(root/'data/metadata/server_migration/verification.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result))
'''

def audit():
    r=subprocess.run(['ssh','-o','BatchMode=yes',HOST,'python3 - '+REMOTE], input=REMOTE_AUDIT,
                     text=True,capture_output=True,check=True)
    result=json.loads(r.stdout)
    (META/'remote_verification.json').write_text(json.dumps(result,indent=2))
    return result

def main():
    inv=json.loads((META/'inventory.json').read_text(encoding='utf-8'))
    subprocess.run(['ssh',HOST,'mkdir -p '+REMOTE+'/data/metadata/server_migration'],check=True)
    subprocess.run(['scp',str(META/'inventory.json'),HOST+':'+REMOTE+'/data/metadata/server_migration/inventory.json'],check=True)
    plan=audit();needed=set(plan['needed'])
    priority=lambda r:(0 if r['relative_path'].startswith('data/raw/forest_type_cvp') else 2 if r['relative_path'].startswith('data/raw/') else 1,r['relative_path'])
    records=sorted([r for r in inv['records'] if r['relative_path'] in needed],key=priority)
    print('Already verified:',plan['verified_files'],'transfer files:',len(records),'bytes:',sum(r['bytes'] for r in records),flush=True)
    for batchname,group in [('CVP',[r for r in records if priority(r)[0]==0]),
                            ('STRUCTURED_CODE',[r for r in records if priority(r)[0]==1]),
                            ('RAW',[r for r in records if priority(r)[0]==2])]:
        if not group:continue
        proc=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ServerAliveInterval=60',HOST,'tar -xf - -C '+REMOTE],stdin=subprocess.PIPE)
        with tarfile.open(fileobj=proc.stdin,mode='w|') as tar:
            for r in group:
                p=Path(r['original_path'])
                if p.stat().st_size!=r['bytes']:raise RuntimeError('Local source changed during migration: '+str(p))
                tar.add(p,arcname=r['relative_path'],recursive=False)
                if r['bytes']>10_000_000:print('STREAMED',r['relative_path'],r['bytes'],flush=True)
        proc.stdin.close()
        if proc.wait()!=0:raise RuntimeError('Transfer interrupted; rerun to verify and resume file-by-file')
        result=audit()
        print(batchname,'verified',result['verified_files'],'remaining',len(result['needed']),flush=True)
    result=audit()
    if result['needed']:raise RuntimeError('Migration hash audit incomplete')
    print('MIGRATION_SHA256_PASS',result['verified_files'],result['verified_bytes'],flush=True)

if __name__=='__main__':main()
