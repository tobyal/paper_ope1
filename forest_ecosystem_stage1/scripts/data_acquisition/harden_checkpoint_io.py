"""After workers exit, preserve verified payloads across transient publish errors."""
import shutil
from common import *

def run():
    path=ROOT/'scripts/data_acquisition/processing_store.py';source=path.read_text(encoding='utf-8')
    if 'def publish_with_retry' in source:return
    archive=META/'scientific_revision_history/storage_before_publish_retry.py';archive.parent.mkdir(parents=True,exist_ok=True)
    if not archive.exists():shutil.copy2(path,archive)
    source=source.replace('from forest_spatial_index import OUT', '''from forest_spatial_index import OUT,ERA

STORAGE_ENGINE_SHA=hash_file(__file__)

def publish_with_retry(source,target):
    # Windows readers / indexers can transiently prevent an atomic replacement.
    # Keep the validated checkpoint and staged file if the bounded retry fails.
    for attempt in range(9):
        try:os.replace(source,target);return
        except PermissionError:
            if attempt==8:raise
            time.sleep(min(.1*2**attempt,1))
''')
    source=source.replace("storage_engine_sha256=hash_file(__file__)","storage_engine_sha256=STORAGE_ENGINE_SHA")
    source=source.replace('    def __init__(self,path=None):', '''    def __init__(self,path=None):
        if list(ERA)[:6]!=[.1,0.,-180.05,0.,-.1,90.05]:raise ValueError('Registered ERA5 grid geometry changed; review grid version before reusing checkpoints')''')
    marker="self.db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, dataset TEXT, region TEXT, year INTEGER, state TEXT, signature TEXT, payload BLOB, sha TEXT, provenance TEXT, error TEXT, utc TEXT)');self.db.commit()"
    assert marker in source
    source=source.replace(marker,marker+"\n        self.db.execute('CREATE TABLE IF NOT EXISTS attempt_errors (processing_id TEXT, error TEXT, utc TEXT)');self.db.commit()")
    marker="    def failure(self,sig,error):\n        key=identity(sig)"
    assert marker in source
    source=source.replace(marker,marker+'''
        self.db.execute('INSERT INTO attempt_errors VALUES (?,?,?)',(key,safe_error(error),now()))
        previous=self.db.execute('SELECT payload,sha,state FROM jobs WHERE id=?',(key,)).fetchone()
        if previous and previous[2]=='VERIFIED' and hashlib.sha256(previous[0]).hexdigest()==previous[1]:
            self.db.commit();return
''')
    source=source.replace('os.replace(part,path)','publish_with_retry(part,path)').replace('os.replace(temp,path)','publish_with_retry(temp,path)')
    compile(source,str(path),'exec');path.write_text(source,encoding='utf-8')
    save_json(REPORT/'checkpoint_publish_hardening.json',dict(utc=now(),old_source_sha256=hash_file(archive),new_source_sha256=hash_file(path),reason='Observed Windows PermissionError while an independent reader held a Parquet file; a valid payload must not be lost because publication temporarily fails',scientific_algorithms_changed=False))

if __name__=='__main__':run()
