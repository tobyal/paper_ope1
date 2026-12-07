"""Authorize transport-only recovery using retained data, without downloading again."""
import ast,datetime as dt,json,sys,xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import ROOT,META,REPORT,hash_file,save_json

def functions(path):
    return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef)}

def main():
    q=ROOT/'data/processed/final_research_dataset_v1/quality_control'
    old=ROOT/'data/metadata/server_migration/code_history/stage1c_modis_initial.py';new=ROOT/'scripts/data_acquisition/stage1c_modis.py'
    before,after=functions(old),functions(new);checked=[k for k in before if k!='main']
    if any(before[k]!=after[k] for k in checked):raise ValueError('Scientific function changed')
    suites=list(ET.parse(REPORT/'stage1c_timeout_recovery_tests.xml').getroot().iter('testsuite'))
    if sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in suites):raise ValueError('Timeout regression tests failed')
    preserved={}
    for label,folder in [('modis',q/'modis/block_checkpoints'),('fire',q/'D8/blocks'),('gpp_repair',q/'gpp_repair_2014/ecology_blocks')]:
        rows=[]
        for receipt in sorted(folder.rglob('*.json')):
            p=json.loads(receipt.read_text());data=receipt.with_suffix('.parquet')
            if not data.exists() or hash_file(data)!=p['sha256']:raise ValueError('Verified checkpoint changed: '+str(receipt.relative_to(ROOT)))
            rows.append({'path':str(data.relative_to(ROOT)),'identity':p['identity'],'sha256':p['sha256']})
        preserved[label]=rows;print('RETAINED_CHECKPOINTS_VERIFIED',label,len(rows),flush=True)
    previous=q/'modis/implementation_compatibility.json';archive=META/'server_migration/code_history/timeout_recovery_20261206/implementation_compatibility_before.json'
    if not archive.exists():archive.write_bytes(previous.read_bytes())
    implementation={'driver':hash_file(new),'transport':hash_file(ROOT/'scripts/data_acquisition/stage1c_stream.py'),
      'bridge':hash_file(ROOT/'scripts/data_acquisition/stage1c_process_bridge.py'),'bridge_worker':hash_file(ROOT/'scripts/data_acquisition/stage1c_http_bridge_worker.py')}
    result={'status':'PASS','utc':dt.datetime.now(dt.timezone.utc).isoformat(),'scientific_functions_AST_unchanged':checked,
      'implementation':implementation,'verified_blocks_preserved':preserved['modis'],
      'retained_checkpoint_counts':{k:len(v) for k,v in preserved.items()},'no_repeated_remote_downloads':True,
      'engineering_tests':'reports/stage1c_timeout_recovery_tests.xml',
      'changes':'Reserve metadata capacity inside the PC cap, release data leases before signature invalidation, singleflight refresh outside cache lock, clear only exactly recovered Range errors; source values/QA/aggregation unchanged.'}
    save_json(previous,result);save_json(REPORT/'stage1c_timeout_recovery.json',result|{'all_retained_checkpoints':preserved})
    print('TIMEOUT_RECOVERY_COMPATIBILITY_PASS',flush=True)

if __name__=='__main__':main()
