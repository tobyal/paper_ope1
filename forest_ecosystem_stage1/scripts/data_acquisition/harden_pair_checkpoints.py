"""Upgrade only resume metadata after writers exit; preserve all numeric payloads."""
import json,sqlite3,shutil
from common import *
from forest_spatial_index import OUT
from paired_checkpoint_identity import expected_inputs

def run():
    path=ROOT/'scripts/data_acquisition/processing_store.py';source=path.read_text(encoding='utf-8')
    if 'paired_input_bindings' in source:
        assert (REPORT/'paired_checkpoint_identity_upgrade.json').exists();return
    with process_lock(META/'.processing-export.lock'):
        from processing_store import Store
        store=Store();updates=[];audit=[]
        for key,signature,payload,sha,provenance in store.db.execute("SELECT id,signature,payload,sha,provenance FROM jobs WHERE dataset='PAIR' AND state='VERIFIED'").fetchall():
            sig=json.loads(signature);prov=json.loads(provenance);bindings=expected_inputs(store.db,sig)
            prov.update(paired_input_bindings=bindings,paired_binding_validator_sha256=hash_file(ROOT/'scripts/data_acquisition/paired_checkpoint_identity.py'),resume_identity_upgrade=dict(utc=now(),numeric_payload_unchanged=True,source_reread=False,validator_sha256=hash_file(ROOT/'scripts/data_acquisition/paired_checkpoint_identity.py')))
            updates.append((json.dumps(prov),key));audit.append(dict(processing_id=key,unchanged_payload_sha256=sha,input_processing_ids={ds:b['processing_id'] for ds,b in bindings.items()}))
        marker="        index_path=META/'processing_export_index.json'"
        assert marker in source
        new=source.replace(marker,'''
        if sig['dataset']=='PAIR':
            from paired_checkpoint_identity import expected_inputs
            prior=self.db.execute("SELECT provenance FROM jobs WHERE id=? AND state='VERIFIED'",(key,)).fetchone()
            if not prior:return False
            try:
                if json.loads(prior[0]).get('paired_input_bindings')!=expected_inputs(self.db,sig):return False
            except (ValueError,KeyError,FileNotFoundError):return False
'''+marker,1)
        marker="        provenance=dict(provenance,storage_engine_sha256=STORAGE_ENGINE_SHA)"
        assert marker in new
        new=new.replace(marker,marker+'''
        if sig['dataset']=='PAIR' and self.path.resolve()==(OUT/'quality_control/processing.sqlite').resolve():
            from paired_checkpoint_identity import expected_inputs
            provenance['paired_input_bindings']=expected_inputs(self.db,sig)
            provenance['paired_binding_validator_sha256']=hash_file(ROOT/'scripts/data_acquisition/paired_checkpoint_identity.py')
''')
        compile(new,str(path),'exec')
        archive=META/'scientific_revision_history/storage_before_pair_bindings.py'
        if not archive.exists():shutil.copy2(path,archive)
        backup=OUT/'quality_control/revision_history/before_pair_bindings.sqlite';backup.parent.mkdir(parents=True,exist_ok=True)
        if not backup.exists():
            destination=sqlite3.connect(backup);store.db.backup(destination);destination.close()
        store.db.execute('BEGIN IMMEDIATE')
        try:
            store.db.executemany('UPDATE jobs SET provenance=? WHERE id=?',updates);path.write_text(new,encoding='utf-8');store.db.commit()
        except Exception:
            store.db.rollback();shutil.copy2(archive,path);raise
        save_json(REPORT/'paired_checkpoint_identity_upgrade.json',dict(utc=now(),upgraded_pairs=len(audit),numeric_payloads_changed=False,source_data_reread=False,backup=str(backup),backup_sha256=hash_file(backup),records=audit))
        store._export_locked();print(f'Bound {len(audit)} paired checkpoints to verified input identities; numeric payloads unchanged',flush=True)

if __name__=='__main__':run()
