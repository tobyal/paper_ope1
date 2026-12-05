"""Finite local final audit, after all pilot writers and reviewed retries exit."""
import json,subprocess,sys,shutil,psutil
from common import *
from processing_store import Store,code_version,check_budget

def run_script(name,*args):
    log_path=LOG/f'stage1b_final_{Path(name).stem}.log'
    print('START',name,now(),flush=True)
    with log_path.open('w',encoding='utf-8') as stream:
        subprocess.run([sys.executable,str(ROOT/'scripts/data_acquisition'/name),*args],cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,check=True)
    print('DONE',name,now(),flush=True)

def run():
    for process in psutil.process_iter(['name','cmdline']):
        if not (process.info['name'] or '').lower().startswith('python'):continue
        command=' '.join(process.info['cmdline'] or [])
        if any(script in command for script in ['run_modis_partition.py','acquire_pilot_auxiliary.py','retry_reviewed_gpp_year.py','finish_reviewed_gpp.py']):
            raise RuntimeError('Pilot writer still active; final audit must wait')
    code_version();check_budget();store=Store();store.export()
    counts=dict(store.db.execute("SELECT dataset,count(*) FROM jobs WHERE state='VERIFIED' GROUP BY dataset"))
    assert counts==dict(D2=240,D3=1656,D4=1656,PAIR=1656,D6=36,D8=484),counts
    # Every source catalogue is already cached. The manifest rebuild must not
    # silently turn finalization into a new discovery/download task.
    for ds in ['D3','D4','D8']:
        for region in ['southeast','northeast']:
            for year in range(2000 if ds=='D8' else 2003,2021):
                assert (META/'stac_continuous'/ds/region/f'{year}.json').exists()
    for script in ['build_continuous_manifest.py','coverage_validation.py','audit_pilot_auxiliary.py','audit_native_quality.py','audit_gpp_fill_windows.py','audit_processing_failures.py','audit_logged_retries.py','audit_transfer_accounting.py']:
        run_script(script)
    from coverage_validation import validate_manifest
    integrity=json.loads((REPORT/'project_validation.json').read_text(encoding='utf-8'))
    integrity.update(manifest_coverage=validate_manifest(META/'processing_manifest.jsonl',verify_hashes=False),manifest_coverage_checked_utc=now())
    save_json(REPORT/'project_validation.json',integrity)
    archive=REPORT/'history/stage1b_before_final_acceptance';archive.mkdir(parents=True,exist_ok=True)
    for name in ['tests_stage1b_revised.xml','test_report.md']:
        source=REPORT/name
        if source.exists() and not (archive/name).exists():shutil.copy2(source,archive/name)
    with (LOG/'stage1b_revised_tests.log').open('w',encoding='utf-8') as stream:
        tests=subprocess.run([sys.executable,'-m','pytest','tests','-q','--junitxml=reports/tests_stage1b_revised.xml'],cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT)
    for script in ['report_stage1b_revised.py','report_resource_scenarios.py','report.py']:
        run_script(script)
    with (LOG/'stage1b_final_quality_plot.log').open('w',encoding='utf-8') as stream:
        subprocess.run(['D:/ProgramData/anaconda3/python.exe','scripts/data_acquisition/plot_pilot_quality.py'],cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,check=True)
    save_json(REPORT/'finalization_run.json',dict(utc=now(),verified_jobs=counts,test_exit_code=tests.returncode,scientific_revision=code_version(),national_download_started=False))
    print('FINALIZATION_FINISHED',tests.returncode,now(),flush=True)
    if tests.returncode:raise SystemExit(tests.returncode)

if __name__=='__main__':run()
