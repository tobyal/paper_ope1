"""Manifest only reviewable reports; no raw observations or authentication files."""
import datetime as dt,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,REPORT,hash_file,save_json
paths=set()
for pattern in ['stage1c*','final*','server_migration_report.md','server_migration_tests.xml','national_data_coverage.md','national_forest_sample_statistics.csv']:
    paths.update(p for p in REPORT.glob(pattern) if p.is_file() and p.suffix in ['.md','.json','.xml','.csv'])
destination=REPORT/'stage1c_artifact_manifest.json';paths.discard(destination)
suspect=re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----|[?&](?:sig|access_token|refresh_token|token)=|"(?:access_token|refresh_token|client_secret)"\s*:\s*"',re.I)
records=[]
for path in sorted(paths):
    if suspect.search(path.read_text(encoding='utf-8',errors='replace')):raise ValueError('Credential-like material in selected report: '+path.name)
    records.append({'path':str(path.relative_to(ROOT)),'bytes':path.stat().st_size,'sha256':hash_file(path)})
save_json(destination,{'utc':dt.datetime.now(dt.timezone.utc).isoformat(),'scope':'Reviewable reports only; no raw data, private sockets or credential files',
  'credential_pattern_scan':'PASS','files':records,'total_bytes':sum(r['bytes'] for r in records)})
print('REVIEWABLE_REPORT_MANIFEST',len(records),sum(r['bytes'] for r in records),flush=True)
