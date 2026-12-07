"""Concurrency and checkpoint-ownership tests; no external service is called."""
import json,multiprocessing,sys,time
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
pytestmark=pytest.mark.skipif(sys.platform=='win32',reason='Server file locks require Linux')

def held_slot(queue):
    from stage1c_throttle import slot
    with slot('cpu'):
        start=time.monotonic()
        with slot('cpu'):time.sleep(.06)
        queue.put((start,time.monotonic()))

def test_global_slots_bound_nested_multiprocess_work(tmp_path,monkeypatch):
    import stage1c_throttle as t
    monkeypatch.setattr(t,'STATE',tmp_path)
    (tmp_path/'control.json').write_text(json.dumps({'cpu':2,'gee':2,'pc':2}))
    ctx=multiprocessing.get_context('fork');queue=ctx.Queue();workers=[ctx.Process(target=held_slot,args=(queue,)) for _ in range(6)]
    for p in workers:p.start()
    intervals=[queue.get(timeout=10) for _ in workers]
    for p in workers:p.join(10);assert p.exitcode==0
    events=sorted([(start,1) for start,end in intervals]+[(end,-1) for start,end in intervals]);active=0;peak=0
    for stamp,change in events:active+=change;peak=max(peak,active)
    assert peak==2
    with t.db() as conn:assert conn.execute('SELECT COUNT(*) FROM active').fetchone()[0]==0

def test_slot_exception_releases_lease(tmp_path,monkeypatch):
    import stage1c_throttle as t
    monkeypatch.setattr(t,'STATE',tmp_path)
    (tmp_path/'control.json').write_text(json.dumps({'cpu':1,'gee':1,'pc':1}))
    with pytest.raises(ValueError):
        with t.slot('cpu'):raise ValueError('test')
    with t.slot('cpu'):pass
    with t.db() as conn:assert conn.execute('SELECT COUNT(*) FROM active').fetchone()[0]==0

def test_gpp_batches_cover_each_date_once_and_reuse_existing(tmp_path,monkeypatch):
    import datetime as dt
    import stage1c_gpp_repair_source as g
    monkeypatch.setattr(g,'STATE',tmp_path);(tmp_path/'native_batches').mkdir()
    dates=[{'date':str(dt.date(2014,1,1)+dt.timedelta(days=i))} for i in range(0,365,8)]
    old=[d['date'] for d in dates[1:16]]
    (tmp_path/'native_batches/b0_old.json').write_text(json.dumps({'dates':old}))
    plan={'blocks':[{'block_id':'b0'},{'block_id':'b1'}],'calendar':dates}
    result=list(g.batches(plan))
    for block in ['b0','b1']:
        selected=[calendar for b,calendar in result if b['block_id']==block]
        assert all(len(c)<=15 for c in selected)
        flattened=[d['date'] for c in selected for d in c]
        assert flattened==[d['date'] for d in dates] and len(set(flattened))==46
    assert any([d['date'] for d in c]==old for b,c in result if b['block_id']=='b0')
