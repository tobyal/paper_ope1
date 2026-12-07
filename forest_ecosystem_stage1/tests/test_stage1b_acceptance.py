"""Real pilot acceptance tests. Run after acquisition and final audit, not as fixtures."""
import json,datetime as dt,hashlib,io,sqlite3
import numpy as np,pandas as pd
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
from common import ROOT,META,REPORT,hash_file,REGISTRY
from forest_spatial_index import OUT
from coverage_validation import check_calendar
from processing_store import code_version

def frame(folder):return pd.concat([pd.read_parquet(p) for p in (OUT/folder).glob('year=*/*.parquet')],ignore_index=True)

def test_real_15_complete_core_calendars_per_grid_and_type():
    regions=json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions'];ids=sum([r['grid_ids'] for r in regions],[])
    for ds,folder in [('D2','era5_daily'),('D3','evi_8day'),('D4','gpp_8day')]:
        actual=frame(folder);audit=check_calendar(actual,ds,ids)
        assert audit.complete.all(),audit.loc[~audit.complete].to_dict('records')
        assert set(actual.grid_id)==set(ids)
        if ds=='D2':assert len(actual)==730500 and set(REGISTRY['D2']['bands'])<=set(actual.columns)
        else:assert len(actual)==82800

def test_real_area_moments_and_missingness():
    for folder,prefix in [('evi_8day','evi'),('gpp_8day','gpp')]:
        f=frame(folder);w=f.weight_sum;target=f[prefix+'_target_area_m2'];good=w>0
        assert (w>=0).all() and (w<=target+1e-4).all()
        assert np.allclose(w,f[prefix+'_valid_area_m2'],rtol=0,atol=1e-8)
        assert np.allclose(f.loc[good,prefix+'_weighted_mean'],f.loc[good,'weighted_sum']/w[good],rtol=0,atol=1e-10)
        variance=np.maximum(0,f.loc[good,'weighted_sum_of_squares']/w[good]-(f.loc[good,'weighted_sum']/w[good])**2)
        assert np.allclose(f.loc[good,prefix+'_weighted_std'],np.sqrt(variance),rtol=0,atol=1e-8)
        assert f.loc[~good,prefix+'_weighted_mean'].isna().all()
        assert f.loc[target==0,prefix+'_valid_area_fraction'].isna().all()
        assert (f.forest_map_year<f.date.str[:4].astype(int)).all()

def test_real_temporal_boundaries_and_common_support():
    e=frame('evi_8day');g=frame('gpp_8day');p=frame('quality_control/paired_8day')
    assert (e.period_days==8).all()
    for f in [e,g]:
        start=pd.to_datetime(f.period_start);end=pd.to_datetime(f.period_end)
        assert np.array_equal((end-start).dt.days+1,f.period_days)
    assert set(g.period_days)=={5,6,8}
    assert e.crosses_calendar_year.any()
    assert (pd.to_datetime(e.evi_observation_date_max).dt.year>e.date.str[:4].astype(int)).any()
    keys=['grid_id','date','forest_type'];p=p.set_index(keys);e=e.set_index(keys);g=g.set_index(keys)
    assert len(p)==82800 and set(p.index)==set(e.index)==set(g.index)
    assert np.allclose(p.evi_valid_area_m2,p.gpp_valid_area_m2,rtol=0,atol=1e-8)
    assert (p.evi_valid_area_m2<=e.reindex(p.index).evi_valid_area_m2+1e-4).all()
    assert (p.gpp_valid_area_m2<=g.reindex(p.index).gpp_valid_area_m2+1e-4).all()
    assert p.evi_next_year_observations_excluded_from_pairing.all()
    proof=json.loads((REPORT/'year_end_common_support_validation.json').read_text(encoding='utf-8'))
    assert proof['status']=='PASS' and len(proof['regions'])==2
    assert all(r['saved_results_equal'] and r['next_year_joint_pixels_excluded']>0 for r in proof['regions'])

def test_real_checkpoint_partition_provenance_identity(tmp_path,monkeypatch):
    revision=code_version();manifest=[json.loads(l) for l in (META/'processing_manifest.jsonl').read_text(encoding='utf-8').splitlines()];active={r['processing_id']:r for r in manifest if r['state']=='VERIFIED'}
    source={r['processing_id']:r for r in map(json.loads,(META/'source_provenance.jsonl').read_text(encoding='utf-8').splitlines())}
    assert set(active)==set(source)
    c=sqlite3.connect(OUT/'quality_control/processing.sqlite');counts={};seen={}
    for key,payload,sha in c.execute("SELECT id,payload,sha FROM jobs WHERE state='VERIFIED'"):
        assert hashlib.sha256(payload).hexdigest()==sha;f=pd.read_parquet(io.BytesIO(payload));assert set(f.processing_id)=={key};counts[key]=len(f)
    assert set(counts)==set(active)
    log_audit=json.loads((REPORT/'logged_native_read_failure_resolution.json').read_text(encoding='utf-8'))
    assert log_audit['unresolved']==0
    for r in active.values():
        assert counts[r['processing_id']]==r['rows']
        if r['dataset'] in ['D2','D3','D4','PAIR']:assert r['signature']['code_version']==revision
        seen[r['output_path']]=r['output_sha256']
    for path,sha in seen.items():assert hash_file(path)==sha
    pairs=[r for r in active.values() if r['dataset']=='PAIR']
    for pair in pairs:
        bindings=source[pair['processing_id']]['provenance']['paired_input_bindings']
        assert set(bindings)=={'D3','D4'}
        for ds,binding in bindings.items():
            original=active[binding['processing_id']]
            assert original['dataset']==ds and original['payload_sha256']==binding['payload_sha256']
            assert original['signature']['date']==pair['signature']['date']
            assert sorted(original['signature']['sources'],key=lambda x:x['item'])==binding['sources']
    # Change only an isolated copy of the actual source catalogue: the old pair
    # must no longer be accepted, even though its numeric file is unchanged.
    import paired_checkpoint_identity as binding_module,pytest,shutil
    sample=pairs[0]['signature'];shutil.copy2(META/'pilot_regions.json',tmp_path/'pilot_regions.json')
    for ds in ['D3','D4']:
        path=Path('stac_continuous')/ds/sample['region']/f"{sample['year']}.json"
        (tmp_path/path).parent.mkdir(parents=True,exist_ok=True);shutil.copy2(META/path,tmp_path/path)
    with monkeypatch.context() as scope:
        scope.setattr(binding_module,'META',tmp_path)
        assert binding_module.expected_inputs(c,sample)==source[pairs[0]['processing_id']]['provenance']['paired_input_bindings']
        path=tmp_path/'stac_continuous/D3'/sample['region']/f"{sample['year']}.json";catalog=json.loads(path.read_text(encoding='utf-8'))
        original_id=source[pairs[0]['processing_id']]['provenance']['paired_input_bindings']['D3']['sources'][0]['item']
        item=next(x for x in catalog['features'] if x['id']==original_id);item['id']='isolated-source-identity-change'
        path.write_text(json.dumps(catalog),encoding='utf-8')
        with pytest.raises(ValueError,match='source batch changed'):binding_module.expected_inputs(c,sample)

def test_real_auxiliary_calendars_and_original_integrity():
    aux=json.loads((REPORT/'auxiliary_validation.json').read_text(encoding='utf-8'));assert aux['complete'] and not aux['errors']
    integrity=json.loads((REPORT/'project_validation.json').read_text(encoding='utf-8'));assert integrity['file_integrity']=='PASS' and not integrity['failures']
    from catalog import proofs
    import os
    if os.environ.get('FOREST_PATH_MAP'):
        # Migration explicitly excludes deprecated D1; retain its historical
        # report unchanged and require every other verified source to be present.
        expected={r['path'] for r in integrity['files'] if '/forest_type/' not in r['path'].replace('\\','/')}
    else:expected={r['path'] for r in integrity['files']}
    assert expected=={p['path'] for p in proofs(False)}
    evidence=json.loads((REPORT/'temporal_boundary_validation.json').read_text(encoding='utf-8'));assert evidence['status']=='PASS' and len(evidence['results'])==4

def test_verified_payload_survives_transient_export_error(tmp_path):
    from processing_store import Store
    s=Store(tmp_path/'fixture.sqlite');sig=dict(dataset='D3',region='fixture',year=2003)
    s.save(sig,pd.DataFrame(dict(grid_id=['isolated-fixture'],date=['2003-01-01'],forest_type=['natural'],value=[.2])),dict(source='fixture only'))
    s.failure(sig,PermissionError('isolated Windows publish-error fixture'))
    assert s.cached(sig) and s.db.execute('SELECT count(*) FROM attempt_errors').fetchone()[0]==1

def test_reviewed_gpp_versions_are_unique_and_documented():
    report=json.loads((REPORT/'gpp_production_version_review.json').read_text(encoding='utf-8'));assert report['active_catalogue_changed'] and not report['collection_changed']
    for row in report['decisions']:
        assert row['selected_item']==max(row['candidate_ids'],key=lambda x:x.rsplit('.',1)[-1])
    for region in ['southeast','northeast']:
        obj=json.loads((META/'stac_continuous/D4'/region/'2014.json').read_text(encoding='utf-8'))
        keys=[tuple(x['id'].split('.')[:-1]) for x in obj['features']];assert len(keys)==len(set(keys))
