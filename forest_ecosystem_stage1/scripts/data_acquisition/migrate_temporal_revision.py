"""Audited v2 -> v3 metadata migration; retain all old payloads and a DB backup.

No changed EVI numerical result is relabelled as v3: year-end EVI is invalidated
for actual source recomputation. Other QA predicates and area moments are
unchanged; paired year-end results already excluded next-year observations.
Run only after all v2 D2/D3/D4/PAIR writers have exited.
"""
import io,json,sqlite3,shutil,datetime as dt,hashlib,collections
import pandas as pd
from common import *
from processing_store import Store,identity
from forest_spatial_index import OUT
from native_quality_control import QC_SHA,QC_VERSION
from build_research_dataset import pair_signature

def run():
    old=json.loads((META/'scientific_revision_history/v2/revision.json').read_text())
    current=json.loads((META/'processing_scientific_revision.json').read_text())
    files={n:hash_file(ROOT/'scripts/data_acquisition'/n) for n in old['scientific_files']}
    version=identity(dict(files=files,qa_sha256=QC_SHA))
    if current['scientific_revision']==version:
        print('Revision already migrated');return
    if current!=old:raise ValueError('Unknown starting revision; explicit audit required')
    unchanged=['stream_stac.py','forest_spatial_index.py','aggregate_evi.py','aggregate_gpp.py','extract_era5.py']
    assert all(files[n]==old['scientific_files'][n] for n in unchanged)
    regions={x['region_id']:x for x in json.loads((META/'pilot_regions.json').read_text())['regions']}
    store=Store();history=OUT/'quality_control/revision_history/v2';history.mkdir(parents=True,exist_ok=True)
    backup=history/'processing_before_v3.sqlite'
    with process_lock(META/'.processing-export.lock'):
        if not backup.exists():
            destination=sqlite3.connect(backup);store.db.backup(destination);destination.close()
        for path in [META/'processing_manifest.jsonl',META/'source_provenance.jsonl',META/'processing_export_index.json']:
            dest=history/path.name
            if path.exists() and not dest.exists():shutil.copy2(path,dest)
        rows=store.db.execute("SELECT * FROM jobs WHERE state='VERIFIED' AND dataset IN ('D2','D3','D4','PAIR')").fetchall()
        changes=[];inserts=[];states=[]
        for key,dataset,region,year,state,signature,payload,sha,provenance,error,utc in rows:
            sig=json.loads(signature);assert sig['code_version']==old['scientific_revision']
            assert hashlib.sha256(payload).hexdigest()==sha
            date=dt.date.fromisoformat(sig['date']) if 'date' in sig else None
            is_yearend=date and (date+dt.timedelta(days=7)).year!=year
            record=dict(old_processing_id=key,dataset=dataset,region=region,year=year,date=str(date) if date else None,old_payload_sha256=sha)
            if dataset=='D3' and is_yearend:
                states.append(('SUPERSEDED_TEMPORAL_RECOMPUTE',key));record['action']='recompute native source: v2 excluded valid next-year DOY';changes.append(record);continue
            sig['code_version']=version
            if 'qa_sha256' in sig:sig['qa_sha256']=QC_SHA
            if dataset=='PAIR':sig=pair_signature(regions[region],year,str(date),sig['forest_map_year'],version)
            frame=pd.read_parquet(io.BytesIO(payload));before=frame.copy()
            if 'qa_version' in frame:frame['qa_version']=QC_VERSION
            if dataset=='D3':
                frame['evi_observation_doy_basis']='unwrapped relative to composite-start year'
                for bound in ['min','max']:
                    frame['evi_observation_date_'+bound]=[(dt.date(year,1,1)+dt.timedelta(days=int(d)-1)).isoformat() if pd.notna(d) else None for d in frame['evi_observation_doy_'+bound]]
                frame['crosses_calendar_year']=False
            if dataset=='PAIR':
                frame['paired_period_end']=str(min(date+dt.timedelta(days=7),dt.date(year,12,31)))
                frame['evi_next_year_observations_excluded_from_pairing']=True
            # Exact equality of every pre-existing scientific/numerical column.
            columns=[c for c in before.columns if c not in ['processing_id','qa_version']]
            pd.testing.assert_frame_equal(before[columns],frame[columns],check_exact=True)
            newkey=identity(sig);frame['processing_id']=newkey
            out=io.BytesIO();frame.to_parquet(out,index=False,compression='zstd');newpayload=out.getvalue();newsha=hashlib.sha256(newpayload).hexdigest()
            prov=json.loads(provenance);prov['temporal_revision_migration']=dict(previous_processing_id=key,previous_payload_sha256=sha,scientific_values_exactly_preserved=True,raw_retrieval_repeated=False,metadata_columns_changed=['processing_id','qa_version']+sorted(set(frame.columns)-set(before.columns)),evidence='reports/temporal_revision_migration.json')
            prov['storage_engine_sha256']=hash_file(ROOT/'scripts/data_acquisition/processing_store.py')
            inserts.append((newkey,dataset,region,year,'VERIFIED',json.dumps(sig,sort_keys=True),newpayload,newsha,json.dumps(prov),None,now()))
            states.append(('SUPERSEDED_EQUIVALENT',key));record.update(action='exact scientific values preserved; provenance/temporal metadata upgraded',new_processing_id=newkey,new_payload_sha256=newsha);changes.append(record)
        store.db.execute('BEGIN IMMEDIATE')
        try:
            store.db.executemany('UPDATE jobs SET state=? WHERE id=?',states)
            store.db.executemany('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)',inserts)
            store.db.commit()
        except Exception:store.db.rollback();raise
        report=dict(utc=now(),old_revision=old['scientific_revision'],new_revision=version,qa_sha256=QC_SHA,backup=str(backup),backup_sha256=hash_file(backup),unchanged_modules=unchanged,counts=dict(collections.Counter(x['action'] for x in changes)),changes=changes,source_evidence=['reports/modis_temporal_anomalies.json','reports/modis_observation_doy_temporal_probe.json'],old_payloads_retained=True,raw_files_deleted=0)
        save_json(REPORT/'temporal_revision_migration.json',report)
        save_json(META/'processing_scientific_revision.json',dict(scientific_revision=version,scientific_files=files,qa_sha256=QC_SHA,previous_revision=old['scientific_revision'],compatibility_note='Audited selective migration; D3 year-end invalidated, every other scientific column exactly equal; old payloads retained',migration_report_sha256=hash_file(REPORT/'temporal_revision_migration.json')))
        store._export_locked()
    print(json.dumps(report['counts']))

if __name__=='__main__':run()
