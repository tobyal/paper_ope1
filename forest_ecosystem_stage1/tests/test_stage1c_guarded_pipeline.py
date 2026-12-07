"""Exercise the production wrapper's bounded recovery with no remote requests."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import stage1c_guarded_pipeline as guard

RANGE_TIMEOUT='Native source range body exceeded bounded wall time'

def test_wrapped_native_range_timeout_is_transient():
    assert guard.classify_failure('RuntimeError: '+RANGE_TIMEOUT)=='TRANSIENT_NETWORK_FAILURE'

@pytest.mark.parametrize('fatal',['checksum mismatch','geometry changed','quota exceeded','permission denied','unauthenticated','invalid_scope'])
def test_integrity_or_access_failure_overrides_transient(fatal):
    assert guard.classify_failure(RANGE_TIMEOUT+'\n'+fatal)=='INTEGRITY_OR_ACCESS_FAILURE'

def test_unrelated_failure_requires_inspection():
    assert guard.classify_failure('RuntimeError: Unexpected field')=='UNCLASSIFIED_FAILURE'

@pytest.mark.skipif(sys.platform=='win32',reason='Server guard locks require Linux')
@pytest.mark.parametrize('codes,expected_sleeps,expected_status,expected_attempt',[
    ([1,0],[30],'DRIVER_FINISHED_PENDING_DATA_ACCEPTANCE',1),
    ([1,1,1,1],[30,120,300],'STOPPED_REQUIRES_INSPECTION',3),
])
def test_structured_range_error_resumes_but_is_bounded(tmp_path,monkeypatch,codes,expected_sleeps,expected_status,expected_attempt):
    monkeypatch.setattr(guard,'ROOT',tmp_path)
    monkeypatch.setattr(guard,'META',tmp_path/'metadata')
    (tmp_path/'logs').mkdir()
    progress=tmp_path/'data/processed/final_research_dataset_v1/quality_control/modis/progress.json'
    progress.parent.mkdir(parents=True)
    results=iter(codes)
    calls=[]
    sleeps=[]
    class FakeProcess:
        pid=1234
        def __init__(self,args,**kwargs):
            calls.append(args)
            kwargs['stdout'].write('RuntimeError: Native block failures; completed blocks retained, affected date not published\n')
            progress.write_text(json.dumps({'errors':[{'type':'RuntimeError','error':RANGE_TIMEOUT}]}))
        def wait(self):return next(results)
    monkeypatch.setattr(guard.subprocess,'Popen',FakeProcess)
    monkeypatch.setattr(guard.time,'sleep',sleeps.append)
    # Keep the production freshness check deterministic on coarse-mtime filesystems.
    monkeypatch.setattr(guard.time,'time',lambda:1.0)
    guard.main('modis',max_resumes=3)
    state=json.loads((tmp_path/'metadata/performance/guards/modis.json').read_text())
    assert len(calls)==len(codes)
    assert sleeps==expected_sleeps
    assert state['status']==expected_status and state['attempt']==expected_attempt
    if expected_status=='STOPPED_REQUIRES_INSPECTION':
        assert state['failure_class']=='TRANSIENT_NETWORK_FAILURE'
        assert RANGE_TIMEOUT in state['error']
        assert state['verified_checkpoints_preserved'] is True
