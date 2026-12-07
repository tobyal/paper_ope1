"""Deterministic transport regressions; never requests remote scientific data."""
import concurrent.futures,contextlib,datetime as dt,hashlib,json,sys,threading,time
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
pytestmark=pytest.mark.skipif(sys.platform=='win32',reason='Server leases require Linux')

def test_metadata_slot_available_while_data_capacity_held(tmp_path,monkeypatch):
    import stage1c_throttle as t
    monkeypatch.setattr(t,'STATE',tmp_path)
    (tmp_path/'control.json').write_text(json.dumps({'pc':2}))
    entered=threading.Event();release=threading.Event()
    def reader():
        with t.slot('pc'):entered.set();release.wait(3)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(reader);assert entered.wait(2)
        try:
            with t.slot('pc',metadata=True):pass
        finally:release.set()
        future.result(timeout=2)

def test_403_invalidation_releases_range_lease(tmp_path,monkeypatch):
    import stage1c_stream as s,stage1c_throttle as t
    monkeypatch.setattr(t,'STATE',tmp_path);(tmp_path/'control.json').write_text(json.dumps({'pc':2,'pc_rps':1000}))
    monkeypatch.delenv('FOREST_COG_PROXY',raising=False)
    monkeypatch.setattr(s,'signed_url',lambda href:'https://example.invalid/unit-test')
    invalidated=[];closed=[]
    def invalidate(href):
        assert getattr(t.LOCAL,'depths',{}).get('pc',0)==0
        invalidated.append(href)
    monkeypatch.setattr(s,'invalidate_signature',invalidate)
    class Response:
        headers={'Content-Range':'bytes 0-3/4'}
        def __init__(self,status):self.status_code=status
        def __enter__(self):return self
        def __exit__(self,*a):closed.append(self.status_code)
        def raise_for_status(self):assert self.status_code==206
        def iter_content(self,n):yield b'abcd'
    responses=iter([Response(403),Response(206)])
    monkeypatch.setattr(s.HTTP_SESSION,'get',lambda *a,**k:next(responses))
    assert s.fetch_range('source','bytes=0-3')[0]==b'abcd'
    assert invalidated==['source'] and closed==[403,206]

def test_refresh_singleflight_never_holds_cache_lock_during_network(monkeypatch):
    import stage1c_signing_broker as b
    monkeypatch.setattr(b,'_SAS_CACHE',{});monkeypatch.setattr(b,'INFLIGHT',set());monkeypatch.setattr(b,'FAILURES',{})
    monkeypatch.setattr(b,'COUNTERS',{'client_sign_calls':0,'upstream_cache_misses':0})
    began=threading.Event();release=threading.Event();calls=[]
    def fetch(href):
        calls.append(href);began.set();assert release.wait(3)
        return ('unit-test-query',dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1))
    monkeypatch.setattr(b,'fetch_signature',fetch)
    href='https://test.blob.core.windows.net/container/source.tif'
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures=[pool.submit(b.cached_signature,href) for _ in range(8)]
        assert began.wait(2)
        acquired=b.LOCK.acquire(timeout=.5)
        if acquired:b.LOCK.release()
        release.set();assert acquired
        assert len({f.result(timeout=3) for f in futures})==1
    assert len(calls)==1

def test_recovered_range_clears_only_its_own_failure():
    from stage1c_http_bridge_worker import range_failed,range_succeeded
    row={'unresolved_errors':{},'failed_range_attempts':0,'recovered_range_failures':0}
    range_failed(row,'bytes=0-3',TimeoutError('first'))
    range_failed(row,'bytes=4-7',TimeoutError('second'))
    range_succeeded(row,'bytes=0-3');assert row['error']=='second'
    range_succeeded(row,'bytes=4-7');assert 'error' not in row and row['recovered_range_failures']==2
