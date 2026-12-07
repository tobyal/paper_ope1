"""Read-only migration audit: preserve every historical ID and payload hash."""
from pathlib import Path
import hashlib,io,json,sqlite3,sys,os,platform,subprocess
import pandas as pd,psutil
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts/data_acquisition'))
from common import hash_file,META,save_json
from processing_store import Store,code_version
from runtime_paths import resolve_historical_path

def main():
    out=META/'server_migration';report={'status':'CHECKING','scientific_revision':code_version()}
    database=ROOT/'data/processed/stage1b/quality_control/processing.sqlite'
    before=hash_file(database)
    db=sqlite3.connect('file:'+database.as_posix()+'?mode=ro',uri=True)
    integrity=db.execute('PRAGMA integrity_check').fetchone()[0]
    if integrity!='ok':raise ValueError('SQLite integrity failure')
    counts={};rows={};signatures={};ids=[];historical_states={}
    for key,dataset,state,signature,payload,sha in db.execute('SELECT id,dataset,state,signature,payload,sha FROM jobs'):
        if hashlib.sha256(json.dumps(json.loads(signature),sort_keys=True,default=str).encode()).hexdigest()!=key:raise ValueError('Processing ID changed')
        historical_states[state]=historical_states.get(state,0)+1
        if state!='VERIFIED':continue  # Retained superseded failures are not valid current payloads.
        if hashlib.sha256(payload).hexdigest()!=sha:raise ValueError('Payload hash mismatch')
        frame=pd.read_parquet(io.BytesIO(payload))
        if set(frame.processing_id)!={key}:raise ValueError('Payload processing IDs changed')
        counts[dataset]=counts.get(dataset,0)+1;rows[dataset]=rows.get(dataset,0)+len(frame);ids.append(key)
        signatures.setdefault(dataset,json.loads(signature))
    db.close()
    index=json.loads((META/'processing_export_index.json').read_text());partitions=0
    for record in index.values():
        path=resolve_historical_path(record['path'])
        if not path.exists() or hash_file(path)!=record['sha256']:raise ValueError('Historical output path mapping/hash failed')
        partitions+=1
    manifest_before={n:hash_file(META/n) for n in ['processing_manifest.jsonl','source_provenance.jsonl','processing_export_index.json']}
    # A cached call must recognize the migrated partition and must not silently
    # rebuild exports, change IDs, or write old Windows-path directories.
    store=Store()
    cache_checks={k:store.cached(sig) for k,sig in signatures.items()}
    store.db.close()
    if not all(cache_checks.values()):raise ValueError('Existing task resume not recognized')
    if hash_file(database)!=before:raise ValueError('Read-only checkpoint audit modified database')
    if any(hash_file(META/n)!=sha for n,sha in manifest_before.items()):raise ValueError('Resume modified historical provenance')
    baseline=json.loads((out/'inventory.json').read_text())
    original=next(r for r in baseline['records'] if r['relative_path']=='data/processed/stage1b/quality_control/processing.sqlite')
    if before!=original['sha256']:raise ValueError('Baseline database differs from transferred immutable inventory')
    report.update(status='PASS',sqlite_integrity=integrity,checkpoint_counts=counts,checkpoint_rows=rows,historical_checkpoint_states=historical_states,
                  verified_partitions=partitions,cached_resume_checks=cache_checks,database_sha256=before,
                  unchanged_historical_manifest_sha256=manifest_before,processing_id_set_sha256=hashlib.sha256('\n'.join(sorted(ids)).encode()).hexdigest())
    save_json(out/'checkpoint_restore_audit.json',report)
    resources={'platform':platform.platform(),'cpu_logical':psutil.cpu_count(),'cpu_physical':psutil.cpu_count(logical=False),
               'memory':psutil.virtual_memory()._asdict(),'swap':psutil.swap_memory()._asdict(),'disk':psutil.disk_usage(ROOT)._asdict(),
               'gpu':subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,utilization.gpu','--format=csv,noheader'],text=True).strip().splitlines(),
               'python_executable':sys.executable,'python_version':sys.version,'git':subprocess.check_output(['git','--version'],text=True).strip(),
               'git_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'root':str(ROOT),
               'parallel_stage1c_acquisition_on_windows':False}
    save_json(out/'hardware_resources.json',resources)
    print(json.dumps(report),flush=True)

if __name__=='__main__':main()
