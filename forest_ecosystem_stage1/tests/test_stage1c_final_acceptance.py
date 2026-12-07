"""Acceptance must fail closed; fixtures are never scientific data."""
import json,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))

def test_incomplete_calendar_never_promotes_or_starts_final_audit(tmp_path,monkeypatch):
    import stage1c_final_acceptance as a
    out=tmp_path/'metadata';out.mkdir();report=tmp_path/'reports';report.mkdir()
    version={'status':'FINAL_DATASET_PARTIAL','frozen':False};(out/'dataset_version.json').write_text(json.dumps(version))
    monkeypatch.setattr(a,'OUT',out);monkeypatch.setattr(a,'REPORT',report)
    monkeypatch.setattr(a,'preflight',lambda:{'ecological_dates':['2020-12-26']})
    monkeypatch.setattr(a,'run',lambda script:pytest.fail('Unfinished data must not start final audit'))
    a.main();assert json.loads((out/'dataset_version.json').read_text())==version

def test_existing_frozen_version_is_not_rewritten(tmp_path,monkeypatch):
    import stage1c_final_acceptance as a
    (tmp_path/'dataset_version.json').write_text('{"frozen":true}')
    monkeypatch.setattr(a,'OUT',tmp_path);monkeypatch.setattr(a,'preflight',lambda:pytest.fail('Frozen version touched'))
    a.main();assert (tmp_path/'dataset_version.json').read_text()=='{"frozen":true}'

def test_payload_hash_mismatch_prevents_acceptance(tmp_path,monkeypatch):
    import stage1c_final_acceptance as a
    q=tmp_path/'quality_control';q.mkdir();(q/'block.parquet').write_bytes(b'unit-test-payload')
    (q/'block.json').write_text(json.dumps({'sha256':'0'*64}))
    monkeypatch.setattr(a,'Q',q);monkeypatch.setattr(a,'ROOT',tmp_path)
    with pytest.raises(ValueError,match='checksum mismatch'):a.verify_receipt_payloads()

def test_frozen_metadata_and_writer_guards(tmp_path,monkeypatch):
    import common,stage1c_freeze_guard as guard
    metadata=tmp_path/'data/metadata';(metadata/'final_dataset_v1').mkdir(parents=True)
    (metadata/'final_dataset_v1/dataset_version.json').write_text('{"frozen":true}')
    monkeypatch.setattr(guard,'META',metadata);monkeypatch.setattr(common,'ROOT',tmp_path)
    with pytest.raises(RuntimeError,match='immutable'):guard.require_unfrozen()
    with pytest.raises(RuntimeError,match='immutable'):
        with common.process_lock(tmp_path/'data/processed/final_research_dataset_v1/quality_control/D8/.writer.lock'):pass

def test_missing_or_stale_coverage_review_blocks_freeze(tmp_path,monkeypatch):
    import stage1c_final_acceptance as a
    monkeypatch.setattr(a,'OUT',tmp_path)
    for name in ['national_ecological_availability.csv','regional_ecological_availability.csv','missing_observations.csv','ecological_missing_run_distribution.csv','spatial_grid_registry.parquet']:
        (tmp_path/name).write_bytes(b'test-only-coverage-binding')
    with pytest.raises(RuntimeError,match='assessment before freezing'):a.require_availability_assessment()
    (tmp_path/'data_availability_assessment.json').write_text(json.dumps({'status':'PASS','coverage_sha256':{},'rationale':'test only','limitations':['test only']}))
    with pytest.raises(ValueError,match='stale'):a.require_availability_assessment()
