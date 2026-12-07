"""An in-flight expired URL cannot invalidate a newly cached signature."""
import datetime as dt,hashlib,json,socket,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
pytestmark=pytest.mark.skipif(sys.platform=='win32',reason='Server broker uses Linux IPC')

def test_old_403_does_not_evict_new_signature(monkeypatch):
    import stage1c_signing_broker as broker
    key=('test.blob.core.windows.net','container');current='unit-test-new-signature'
    cache={key:(current,dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1))}
    counts={'client_sign_calls':0,'upstream_cache_misses':0,'cache_invalidations':0,'stale_invalidation_ignored':0}
    monkeypatch.setattr(broker,'_SAS_CACHE',cache);monkeypatch.setattr(broker,'COUNTERS',counts)
    def invalidate(signature):
        client,server=socket.socketpair()
        try:
            client.sendall((json.dumps({'action':'invalidate','href':'https://test.blob.core.windows.net/container/file.tif',
              'signature_fingerprint':hashlib.sha256(signature.encode()).hexdigest()})+'\n').encode())
            broker.Handler(server,None,None)
            assert json.loads(client.recv(4096))=={'ok':True}
        finally:client.close();server.close()
    invalidate('unit-test-old-signature')
    assert key in cache and counts['stale_invalidation_ignored']==1 and counts['cache_invalidations']==0
    invalidate(current)
    assert key not in cache and counts['cache_invalidations']==1
