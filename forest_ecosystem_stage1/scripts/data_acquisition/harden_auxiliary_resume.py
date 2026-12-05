"""Metadata-only auxiliary checkpoint upgrade, after old auxiliary writers exit.

Old results, source provenance and byte payloads are retained. This adds resume
identity fields, with actual mask/index hashes checked, without rereading data.
"""
import json,io,sqlite3,hashlib,shutil
import pandas as pd
from common import *
from processing_store import Store,identity
from forest_spatial_index import OUT,AREA_VERSION

def run():
    with process_lock(META/'.aux-burned.lock',timeout=1),process_lock(META/'.aux-landcover.lock',timeout=1),process_lock(META/'.processing-export.lock'):
        path=ROOT/'scripts/data_acquisition/acquire_pilot_auxiliary.py';source=path.read_text(encoding='utf-8');oldsha=hash_file(path)
        if 'forest_map_sha256=hash_file' in source:
            report=REPORT/'auxiliary_resume_identity_migration.json'
            if not report.exists():raise ValueError('Incomplete identity upgrade: preserve files and audit transaction before resuming')
            assert json.loads(report.read_text(encoding='utf-8'))['current_code_sha256']==oldsha
            print('Auxiliary resume identity already upgraded');return
        oldimport='from forest_spatial_index import OUT,forest_pieces,native_weights,map_year,GRID_VERSION'
        assert oldimport in source
        replacement=source.replace(oldimport,oldimport+',AREA_VERSION')
        oldline='            if store.cached(sig):continue'
        # D6 and D8 indentation differs by one block. Both exact locations must exist.
        insertion="sig.update(grids=region['grid_ids'],forest_map_sha256=hash_file(RAW/f'forest_type_cvp/{fy}pnf.tif'),area_method=AREA_VERSION,spatial_code_sha256=hash_file(ROOT/'scripts/data_acquisition/forest_spatial_index.py'),aggregate_code_sha256=hash_file(ROOT/'scripts/data_acquisition/aggregate_evi.py'))"
        assert source.count('if store.cached(sig):continue')==2
        lines=[]
        for line in replacement.splitlines():
            if line.strip()=='if store.cached(sig):continue':lines.append(line[:len(line)-len(line.lstrip())]+insertion)
            lines.append(line)
        replacement='\n'.join(lines)+'\n'
        history=META/'scientific_revision_history/auxiliary_resume_v1';history.mkdir(parents=True,exist_ok=True)
        archived=history/path.name
        if not archived.exists():shutil.copy2(path,archived)
        store=Store();backup=OUT/'quality_control/revision_history/auxiliary_before_identity_upgrade.sqlite';backup.parent.mkdir(parents=True,exist_ok=True)
        if not backup.exists():
            dest=sqlite3.connect(backup);store.db.backup(dest);dest.close()
        compile(replacement,str(path),'exec');newbytes=replacement.encode('utf-8');newsha=hashlib.sha256(newbytes).hexdigest()
        regions={r['region_id']:r for r in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions']}
        upgrades=[];updates=[];audit=[]
        for key,ds,region,year,state,signature,payload,sha,provenance,error,utc in store.db.execute("SELECT * FROM jobs WHERE dataset IN ('D6','D8') AND state='VERIFIED'").fetchall():
            sig=json.loads(signature);assert sig['code_sha256']==oldsha;assert hashlib.sha256(payload).hexdigest()==sha
            prov=json.loads(provenance);index=prov['spatial_index'];fy=sig['forest_map_year'];cvp_sha=hash_file(RAW/f'forest_type_cvp/{fy}pnf.tif')
            assert index['cvp_sha']==cvp_sha and index['grids']==regions[region]['grid_ids'] and index['method']==AREA_VERSION
            assert hash_file(index['path'])==index['sha256']
            sig.update(code_sha256=newsha,grids=regions[region]['grid_ids'],forest_map_sha256=cvp_sha,area_method=AREA_VERSION,spatial_code_sha256=hash_file(ROOT/'scripts/data_acquisition/forest_spatial_index.py'),aggregate_code_sha256=hash_file(ROOT/'scripts/data_acquisition/aggregate_evi.py'))
            newkey=identity(sig);f=pd.read_parquet(io.BytesIO(payload));before=f.drop(columns='processing_id').copy();f['processing_id']=newkey
            pd.testing.assert_frame_equal(before,f.drop(columns='processing_id'),check_exact=True)
            buf=io.BytesIO();f.to_parquet(buf,index=False,compression='zstd');newpayload=buf.getvalue();newpayloadsha=hashlib.sha256(newpayload).hexdigest()
            prov['resume_identity_migration']=dict(previous_processing_id=key,previous_payload_sha256=sha,source_reread=False,all_scientific_columns_exactly_equal=True,verified_mask_and_grid_identity=True)
            upgrades.append((newkey,ds,region,year,'VERIFIED',json.dumps(sig,sort_keys=True),newpayload,newpayloadsha,json.dumps(prov),None,now()));updates.append(('SUPERSEDED_IDENTITY_HARDENED',key))
            audit.append(dict(old_processing_id=key,new_processing_id=newkey,dataset=ds,region=region,year=year,date=sig.get('date'),old_payload_sha256=sha,new_payload_sha256=newpayloadsha))
        store.db.execute('BEGIN IMMEDIATE')
        try:
            store.db.executemany('UPDATE jobs SET state=? WHERE id=?',updates);store.db.executemany('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)',upgrades);path.write_bytes(newbytes);store.db.commit()
        except Exception:
            store.db.rollback();shutil.copy2(archived,path);raise
        save_json(REPORT/'auxiliary_resume_identity_migration.json',dict(utc=now(),previous_code_sha256=oldsha,current_code_sha256=newsha,backup=str(backup),backup_sha256=hash_file(backup),scientific_values_changed=False,raw_data_reread=False,old_payloads_retained=True,upgraded_jobs=len(audit),records=audit))
        store._export_locked();print(f'Upgraded {len(audit)} auxiliary identities; scientific columns unchanged')

if __name__=='__main__':run()
