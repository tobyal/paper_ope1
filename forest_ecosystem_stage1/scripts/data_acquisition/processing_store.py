"""Transactional checkpoints contain structured results, never source imagery."""
import hashlib,io,json,sqlite3
import pandas as pd
from common import *
from forest_spatial_index import OUT,ERA

STORAGE_ENGINE_SHA=hash_file(__file__)

def publish_with_retry(source,target):
    # Windows readers / indexers can transiently prevent an atomic replacement.
    # Keep the validated checkpoint and staged file if the bounded retry fails.
    for attempt in range(9):
        try:os.replace(source,target);return
        except PermissionError:
            if attempt==8:raise
            time.sleep(min(.1*2**attempt,1))


def identity(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()

def code_version():
    names=['stream_stac.py','native_quality_control.py','forest_spatial_index.py','aggregate_evi.py','aggregate_gpp.py','build_research_dataset.py','extract_era5.py','processing_store.py']
    frozen=META/'processing_scientific_revision.json'
    if frozen.exists():
        revision=json.loads(frozen.read_text())
        if any(hash_file(ROOT/'scripts/data_acquisition'/n)!=sha for n,sha in revision['scientific_files'].items()):raise ValueError('Scientific code changed: review processing revision before resuming')
        return revision['scientific_revision']
    return identity({n:hash_file(ROOT/'scripts/data_acquisition'/n) for n in names if (ROOT/'scripts/data_acquisition'/n).exists()})

class Store:
    def __init__(self,path=None):
        if list(ERA)[:6]!=[.1,0.,-180.05,0.,-.1,90.05]:raise ValueError('Registered ERA5 grid geometry changed; review grid version before reusing checkpoints')
        self.path=Path(path or OUT/'quality_control/processing.sqlite');self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path,timeout=60)
        self.db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, dataset TEXT, region TEXT, year INTEGER, state TEXT, signature TEXT, payload BLOB, sha TEXT, provenance TEXT, error TEXT, utc TEXT)');self.db.commit()
        self.db.execute('CREATE TABLE IF NOT EXISTS attempt_errors (processing_id TEXT, error TEXT, utc TEXT)');self.db.commit()
    def cached(self,sig):
        key=identity(sig);row=self.db.execute('SELECT payload,sha,state FROM jobs WHERE id=?',(key,)).fetchone()
        valid=bool(row and row[2]=='VERIFIED' and row[0] and hashlib.sha256(row[0]).hexdigest()==row[1])
        if not valid:return False
        # Isolated fixture stores do not publish project outputs.
        if self.path.resolve()!=(OUT/'quality_control/processing.sqlite').resolve():return True

        if sig['dataset']=='PAIR':
            from paired_checkpoint_identity import expected_inputs
            prior=self.db.execute("SELECT provenance FROM jobs WHERE id=? AND state='VERIFIED'",(key,)).fetchone()
            if not prior:return False
            try:
                if json.loads(prior[0]).get('paired_input_bindings')!=expected_inputs(self.db,sig):return False
            except (ValueError,KeyError,FileNotFoundError):return False
        index_path=META/'processing_export_index.json'
        index=json.loads(index_path.read_text()) if index_path.exists() else {}
        group='|'.join(map(str,[sig['dataset'],sig['region'],sig['year']]))
        entry=index.get(group)
        if not entry or not resolve_historical_path(entry['path']).exists() or hash_file(entry['path'])!=entry['sha256']:
            self.export()  # Recover a damaged/missing partition from checked payloads.
        return True
    def save(self,sig,frame,provenance):
        key=identity(sig);frame=frame.copy();frame['processing_id']=key
        provenance=dict(provenance,storage_engine_sha256=STORAGE_ENGINE_SHA)
        if sig['dataset']=='PAIR' and self.path.resolve()==(OUT/'quality_control/processing.sqlite').resolve():
            from paired_checkpoint_identity import expected_inputs
            provenance['paired_input_bindings']=expected_inputs(self.db,sig)
            provenance['paired_binding_validator_sha256']=hash_file(ROOT/'scripts/data_acquisition/paired_checkpoint_identity.py')

        buf=io.BytesIO();frame.to_parquet(buf,index=False,compression='zstd');payload=buf.getvalue()
        self.db.execute('INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)',(key,sig['dataset'],sig['region'],sig['year'],'VERIFIED',json.dumps(sig,sort_keys=True),payload,hashlib.sha256(payload).hexdigest(),json.dumps(sanitize(provenance),default=str),None,now()));self.db.commit()
        return key
    def failure(self,sig,error):
        key=identity(sig)
        self.db.execute('INSERT INTO attempt_errors VALUES (?,?,?)',(key,safe_error(error),now()))
        previous=self.db.execute('SELECT payload,sha,state FROM jobs WHERE id=?',(key,)).fetchone()
        if previous and previous[2]=='VERIFIED' and hashlib.sha256(previous[0]).hexdigest()==previous[1]:
            self.db.commit();return

        self.db.execute('INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)',(key,sig['dataset'],sig['region'],sig['year'],'FAILED',json.dumps(sig,sort_keys=True),None,None,None,safe_error(error),now()));self.db.commit()
    def export(self):
        with process_lock(META/'.processing-export.lock'):
            return self._export_locked()
    def _export_locked(self):
        manifest=[];sources=[];groups={}
        index_path=META/'processing_export_index.json';old_index=json.loads(index_path.read_text()) if index_path.exists() else {};new_index={}
        for key,dataset,region,year,state,signature,payload,sha,provenance,error,utc in self.db.execute('SELECT * FROM jobs'):
            rec=dict(processing_id=key,dataset=dataset,region=region,year=year,state=state,signature=json.loads(signature),payload_sha256=sha,error=error,utc=utc)
            if state=='VERIFIED':
                if hashlib.sha256(payload).hexdigest()!=sha:raise ValueError('Checkpoint hash mismatch')
                groups.setdefault((dataset,region,year),[]).append((key,payload,sha))
                sources.append(dict(processing_id=key,provenance=json.loads(provenance)))
            manifest.append(rec)
        names={'D2':'era5_daily','D3':'evi_8day','D4':'gpp_8day','PAIR':'quality_control/paired_8day','D6':'forest_attributes','D8':'disturbances'}
        for (dataset,region,year),payloads in groups.items():
            group='|'.join(map(str,[dataset,region,year]));payload_revision=identity(sorted((key,sha) for key,_,sha in payloads));previous=old_index.get(group)
            if previous and previous['payload_revision']==payload_revision and resolve_historical_path(previous['path']).exists() and hash_file(previous['path'])==previous['sha256']:
                path=resolve_historical_path(previous['path']);sha=previous['sha256'];row_counts=previous['row_counts']
                for m in manifest:
                    if (m['dataset'],m['region'],m['year'])==(dataset,region,year) and m['state']=='VERIFIED':m.update(rows=row_counts[m['processing_id']],output_path=str(path),output_sha256=sha,output_bytes=path.stat().st_size)
                new_index[group]=previous
                continue
            frames=[pd.read_parquet(io.BytesIO(payload)) for _,payload,_ in payloads];row_counts={key:len(frame) for (key,_,_),frame in zip(payloads,frames)}
            frame=pd.concat(frames,ignore_index=True)
            # Revisions must not silently duplicate dates/groups. Current identity
            # versions require an explicit rebuild when such a conflict occurs.
            keys=[x for x in ['grid_id','date','forest_type'] if x in frame]
            if frame.duplicated(keys).any():raise ValueError('Conflicting processing versions in output; explicit review required')
            path=OUT/names[dataset]/f'year={year}'/f'{region}.parquet';path.parent.mkdir(parents=True,exist_ok=True)
            part=path.with_suffix('.parquet.part');frame.to_parquet(part,index=False,compression='zstd');publish_with_retry(part,path);sha=hash_file(path)
            for m in manifest:
                if (m['dataset'],m['region'],m['year'])==(dataset,region,year) and m['state']=='VERIFIED':m.update(rows=row_counts[m['processing_id']],output_path=str(path),output_sha256=sha,output_bytes=path.stat().st_size)
            new_index[group]=dict(path=str(path),sha256=sha,payload_revision=payload_revision,row_counts=row_counts)
        # One writer lock prevents partially interleaved metadata exports.
        for path,rows in [(META/'processing_manifest.jsonl',manifest),(META/'source_provenance.jsonl',sources)]:
            temp=path.with_suffix('.jsonl.tmp');temp.write_text(''.join(json.dumps(sanitize(r),ensure_ascii=False,default=str)+'\n' for r in rows),encoding='utf-8');publish_with_retry(temp,path)
        save_json(index_path,new_index)
        return manifest

def check_budget():
    used=sum(p.stat().st_size for base in [RAW,OUT,ROOT/'data/cache'] if base.exists() for p in base.rglob('*') if p.is_file())
    if used+64*1024**2>CFG['pilot_storage_budget_gib']*1024**3:raise OSError('80 GiB pilot budget reached; existing data retained')
    ensure_space(OUT/'budget_probe',64*1024**2);ensure_space(RAW/'budget_probe',64*1024**2)
    return used
