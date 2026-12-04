"""Inspectable acquisition status, verified public partial-data QA, no fake pilot."""
from pathlib import Path
import json,os,sys,subprocess,platform,shutil
import numpy as np
import pandas as pd
from .config import ROOT,digest,write_json
from .data import modis_qa

SOURCES=[
 ('CVP','https://nesdc.org.cn/sdo/detail?id=672d67777e28174998e6324a','v1 1990-2020','CC BY-NC 4.0','PF/NF labels','category','data/raw/CVP/China_Forest_Planted_Natural_Map_1990_2020.zip','CVP raster and documented category codes unavailable; public API file list empty.'),
 ('ERA5_LAND','https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR','GEE DAILY_AGGR','Copernicus licence; see official catalogue','sm1 sm2 sm3 precipitation T Tdew','m3/m3; m/day; K','data/raw/ERA5_LAND/','GEE/CDS credentials and project absent; no 1981-2020 grid daily data.'),
 ('MOD13Q1_061','https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD13Q1','061','NASA open data','EVI NDVI SummaryQA DetailedQA DayOfYear','scaled EVI','data/raw/MOD13Q1_061/','No verified 061, PF/NF-resolved 2001-2020 samples. Public ORNL subset version unresolved.'),
 ('SRTM','https://developers.google.com/earth-engine/datasets/catalog/USGS_SRTMGL1_003','003','NASA/JPL policy','elevation slope','m; degrees','data/raw/SRTM/','No authenticated GEE or provided raster.')]

def source_manifest():
    rows=[]
    for sid,url,version,license,variables,units,path,notes in SOURCES:
        rows.append(dict(source_id=sid,url=url,product_version=version,license=license,years='1981-2020' if sid=='ERA5_LAND' else '2001-2020',variable=variables,units=units,crs='UNVERIFIED_UNTIL_IMPORT',local_path=path,status='BLOCKED',checksum='',notes=notes))
    subset=ROOT/'data/raw/MOD13Q1_partial/subset_2005.json'
    if subset.exists(): rows.append(dict(source_id='ORNL_MOD13Q1_PARTIAL',url=json.loads(subset.read_text())['header'],product_version='unresolved; not assumed 061',license='NASA open data',years='2005-06-10 to 2005-09-30',variable='all published subset bands',units='raw int with catalogue scale',crs='MODIS sinusoidal; service grid metadata saved',local_path=str(subset.relative_to(ROOT)),status='PASS',checksum=digest(subset),notes='QA-only public partial data; no PF/NF labels; never enters main real pipeline'))
    return pd.DataFrame(rows)

def preflight(folder,cfg):
    import torch
    versions=subprocess.run([sys.executable,'-m','pip','freeze'],capture_output=True,text=True)
    gpu=subprocess.run(['nvidia-smi','--query-gpu=name,memory.total,memory.free','--format=csv'],capture_output=True,text=True)
    credentials={name:(Path.home()/path).is_file() for name,path in {'CDS':'.cdsapirc','Earthdata_netrc':'.netrc','GEE':'.config/earthengine/credentials'}.items()}
    env={'data_mode':cfg['run']['data_mode'],'python':sys.version,'executable':sys.executable,'platform':platform.platform(),'cpu_count':os.cpu_count(),'disk_free_bytes':shutil.disk_usage(ROOT).free,'torch_version':torch.__version__,'cuda_available':torch.cuda.is_available(),'gpu_inventory':gpu.stdout.strip(),'credential_files_present':credentials,'project_env_present':bool(os.environ.get('EARTHENGINE_PROJECT') or os.environ.get('GOOGLE_CLOUD_PROJECT')),'root':str(ROOT)}
    write_json(folder/'environment.json',env)
    (folder/'requirements-actual.txt').write_text(versions.stdout)
    text='# Environment\n\n```json\n'+json.dumps(env,ensure_ascii=False,indent=2)+'\n```\n\nNo secrets were read. GPU 2 is selected for this bounded run; four CPU threads. Remote pre-existing 3D reconstruction code is outside this project.\n'
    (ROOT/'reports/environment.md').write_text(text)
    source_manifest().to_csv(folder/'source_manifest.csv',index=False)
    return env

def partial_modis_quality(folder):
    file=ROOT/'data/raw/MOD13Q1_partial/subset_2005.json'
    if not file.exists(): return {'status':'BLOCKED','reason':'Public MODIS partial subset absent'}
    obj=json.loads(file.read_text()); dates={}
    for row in obj['subset']: dates.setdefault(row['calendar_date'],{})[row['band']]=row
    rows=[]; pixels=[]
    for date,bands in sorted(dates.items()):
        def values(suffix):
            found=[r for k,r in bands.items() if k.endswith(suffix)]
            if len(found)!=1: raise ValueError(f'Band ambiguity {suffix}: {list(bands)}')
            return np.asarray(found[0]['data'])
        raw=values('_EVI'); summary=values('_pixel_reliability'); detailed=values('_VI_Quality')
        scaled,ok=modis_qa(raw,summary,detailed)
        rows.append({'date':date,'raw_pixels':len(raw),'valid_pixels':int(ok.sum()),'valid_fraction':float(ok.mean()),'mean_evi_QA_valid':float(np.nanmean(scaled)) if ok.any() else np.nan,'source_id':'ORNL_MOD13Q1_PARTIAL','data_mode':'real','forest_type':'UNCLASSIFIED','product_version':'UNRESOLVED','status':'PASS','scope':'QA_ONLY'})
        for i in range(len(raw)):
            pixels.append({'date':date,'pixel_index':i,'evi_raw':int(raw[i]),'summary_qa':int(summary[i]),'detailed_qa':int(detailed[i]),'evi':scaled[i],'valid':bool(ok[i]),'source_id':'ORNL_MOD13Q1_PARTIAL','data_mode':'real','source_sha256':digest(file)})
    pd.DataFrame(rows).to_csv(folder/'real_partial_quality.csv',index=False)
    pd.DataFrame(pixels).to_parquet(folder/'real_partial_pixels.parquet',index=False)
    return {'status':'PASS','dates':len(rows),'pixel_observations':len(pixels),'unique_service_cells':obj['nrows']*obj['ncols'],'accepted_pixel_observations':sum(r['valid_pixels'] for r in rows),'complete_research_samples':0,'scientific_use':'none; version and forest-origin unresolved'}

def blockers():
    (ROOT/'reports').mkdir(exist_ok=True)
    rows=source_manifest()
    text='# Real data acquisition blockers\n\nComplete real research samples: **0**. No synthetic fallback is allowed.\n\n'
    for r in rows.itertuples():
        text+=f'## {r.source_id}: {r.status}\n\n- Official source: {r.url}\n- Expected path: `{r.local_path}`\n- Product: {r.product_version}; fields: {r.variable}; units: {r.units}.\n- Evidence: {r.notes}\n\n'
    text+='## Minimum next commands\n\n```bash\n# After local browser authorization, without sharing secrets in chat:\n.venv/bin/pip install earthengine-api\n.venv/bin/earthengine authenticate\n.venv/bin/python scripts/export_gee.py --project YOUR_EXISTING_PROJECT --grid-file data/raw/pilot_grids.geojson --year 1981 --kind climate --dry-run\n# CVP: download the archive AND cvp_pnfm_description_doc.zip using the official portal,\n# place under data/raw/CVP/, record actual category values in data/raw/cvp_codes.json.\n.venv/bin/python scripts/prepare_real.py --help\n.venv/bin/python -m ecofm.cli run --config configs/real_pilot.yaml --resume\n```\n\nNo GEE task is submitted without an explicit --submit. ORNL subset has no forest-origin labels and unresolved collection version; it is isolated in MOD13Q1_partial. Zenodo alternative metadata was inspected (23.2 GB national archives); no automatic product substitution or full-country download.\n'
    (ROOT/'reports/data_acquisition_blockers.md').write_text(text)
    return rows
