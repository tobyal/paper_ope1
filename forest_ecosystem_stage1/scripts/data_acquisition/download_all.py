"""Reproducible Stage 1 entry point. Pilot is default; full manifests are reviewed first."""
import argparse,json
from common import *
from discover import discovery,environment

def pilot(datasets):
    for dataset in datasets:
        try:
            if not (META/'status'/f'{dataset}.json').exists():
                if dataset in ['D2','D6']:environment()
                else:discovery(dataset)
            if dataset not in active_registry():raise ValueError('Inactive/legacy dataset cannot be downloaded')
            if dataset=='D1':
                from migrate_cvp import run
                run()
            elif dataset=='D10':
                from download_zenodo import run
                run(dataset,'pilot')
            elif dataset in ['D3','D4','D8']:
                from download_stac import run
                run(dataset)
            elif dataset in ['D2','D6']:
                from download_gee import run
                run(dataset)
            elif dataset=='D5':
                from download_figshare import run
                run()
            elif dataset=='D7':
                from download_srtm import run
                run()
            elif dataset=='D9':
                from download_hansen import run
                run()
        except Exception as e:
            # One source failure must not suppress independent datasets.
            log('PILOT_DATASET_FAILED',dataset=dataset,error=safe_error(e))

def full(datasets,manifest=None,manifest_sha256=None,storage_budget_gib=80):
    if any(dataset not in active_registry() for dataset in datasets):raise ValueError('Inactive/legacy dataset cannot be downloaded')
    if any(dataset in ['D2','D3','D4'] for dataset in datasets):raise ValueError('Large raw acquisition is frozen: use build_research_dataset.py streaming mode')
    if manifest:
        p=Path(manifest)
        if not manifest_sha256 or hash_file(p)!=manifest_sha256:raise ValueError('Confirm the actual reviewed file manifest SHA-256 before full acquisition')
        rows=[json.loads(s) for s in p.read_text(encoding='utf-8').splitlines() if s.strip()]
        if any(x['dataset'] not in datasets or not x.get('required') or not x.get('china_selection_verified') for x in rows):raise ValueError('Full manifest must contain only required files with verified China spatial selection')
        if any(not isinstance(x.get('expected_bytes'),int) for x in rows):raise ValueError('Full file sizes must be verified before download')
        if sum(x['expected_bytes'] for x in rows)>storage_budget_gib*1024**3:raise OSError('Reviewed manifest exceeds selected storage budget')
        for item in rows:
            target=Path(item['path']).resolve()
            if not target.is_relative_to(RAW.resolve()):raise ValueError('Full download destination escapes the new project raw directory')
            if verified(item['path']):continue
            if item['dataset'] in ['D3','D4','D8']:
                from download_stac import signed_url,ASSETS
                if item.get('asset') not in ASSETS[item['dataset']]:raise ValueError('Unrequested MODIS spectral asset')
                item={**item,'url':signed_url(item['url'])}
            proof=download(item)
            from verify_downloads import raster_info,netcdf_info
            proof.update(status='SAMPLE_VERIFIED',format_validation=netcdf_info(item['path']) if Path(item['path']).suffix.lower() in ['.nc','.nc4'] else raster_info(item['path']))
            save_json(Path(item['path']).with_suffix(Path(item['path']).suffix+'.verified.json'),proof);ledger(proof)
        log('FULL_REVIEWED_MANIFEST_FINISHED',files=len(rows),manifest_sha256=manifest_sha256)
        return
    for dataset in datasets:
        if dataset=='D1':
            from migrate_cvp import run
            run()
        elif dataset=='D10':
            from download_zenodo import run
            run(dataset,'full')
        else:log('FULL_MANIFEST_REQUIRED',dataset=dataset,reason='Pilot files retained. Supply a reviewed China-selected manifest with verified sizes; nationwide/global download is not automatic.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['pilot','full'],default='pilot');p.add_argument('--datasets',nargs='+',default=['D1','D4','D2','D3','D5','D6','D7','D8','D9','D10']);p.add_argument('--manifest');p.add_argument('--manifest-sha256');p.add_argument('--storage-budget-gib',type=float,default=80);a=p.parse_args()
    if a.mode=='pilot':pilot(a.datasets)
    else:full(a.datasets,a.manifest,a.manifest_sha256,a.storage_budget_gib)
