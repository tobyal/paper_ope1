"""Verify server GEE credentials using actual historical native-grid downloads."""
from pathlib import Path
import hashlib,json,os,time,sys
import ee,numpy as np,pandas as pd,requests,rasterio,yaml
from affine import Affine
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'data/metadata/server_migration'
sys.path.insert(0,str(ROOT/'scripts/data_acquisition'))
from server_gee import initialize

def main():
    result={'project':'myproject-516718','status':'VERIFYING','datasets':{}}
    credential=Path.home()/'.config/earthengine/credentials'
    if credential.exists():credential.chmod(0o600)
    initialize(project=result['project'])
    ee.data.setDefaultWorkloadTag('forest-stage1c-migration')
    registry=yaml.safe_load((ROOT/'configs/dataset_registry.yaml').read_text())
    grid=pd.read_parquet(ROOT/'data/metadata/final_dataset_v1/spatial_grid_registry.parquet').iloc[0]
    expected=json.loads((ROOT/'data/metadata/gee_preflight.json').read_text())
    for dataset,year,bands in [('D2',1981,registry['D2']['bands']),('D6',2003,['LC_Type1','QC'])]:
        collection=ee.ImageCollection(registry[dataset]['collection']).filterDate(f'{year}-01-01',f'{year+1}-01-01').sort('system:time_start')
        image=collection.first().select(bands)
        info=ee.Dictionary({'count':collection.size(),'projection':image.select(bands[0]).projection(),'timestamp':image.get('system:time_start')}).getInfo()
        p=info['projection'];old=expected['datasets'][dataset]['projection']
        if p['crs']!=old['crs'] or not np.allclose(p['transform'],old['transform'],rtol=0,atol=1e-8):raise ValueError('Native grid changed: '+dataset)
        af=Affine(*p['transform'])
        if dataset=='D2':
            local=af*Affine.translation(int(grid.grid_col),int(grid.grid_row));shape=(1,1)
            image=image.toDouble().unmask(-9999,False)
        else:
            crs='+proj=sinu +a=6371007.181 +b=6371007.181 +lon_0=0 +units=m'
            x,y=Transformer.from_crs('EPSG:4326',crs,always_xy=True).transform(grid.longitude,grid.latitude)
            c,r=(~af)*(x,y);local=af*Affine.translation(int(c)-4,int(r)-4);shape=(8,8)
            image=image.toUint16().unmask(65535,False)
        dest=OUT/f'gee_{dataset}_{year}_native.tif'
        reused=dest.exists()
        if reused:payload=dest.read_bytes()
        else:
            url=image.getDownloadURL({'name':'migration_'+dataset,'crs':p['crs'],'crs_transform':list(local)[:6],'dimensions':[shape[1],shape[0]],'format':'GEO_TIFF'})
            response=requests.get(url,timeout=(20,120));response.raise_for_status()
            payload=response.content;dest.write_bytes(payload)
        with rasterio.open(dest) as ds:
            values=ds.read()
            if ds.shape!=shape or ds.count!=len(bands) or not np.allclose(list(ds.transform)[:6],list(local)[:6],rtol=0,atol=1e-7):raise ValueError('Downloaded geometry mismatch')
            valid=values!=-9999 if dataset=='D2' else values!=65535
            if not valid.any():raise ValueError('Actual source download has no valid values')
            result['datasets'][dataset]={'status':'PASS','collection':registry[dataset]['collection'],'year':year,'source_info':info,
                'bands':bands,'download_path':str(dest),'sha256':hashlib.sha256(payload).hexdigest(),
                'download_bytes':len(payload),'reused_successful_migration_download':reused,'native_affine':list(local)[:6],'shape':list(shape),
                'dtype':str(values.dtype),'actual_valid_values':int(valid.sum()),'value_min':float(values[valid].min()),'value_max':float(values[valid].max())}
        print(dataset,'HISTORICAL_NATIVE_DOWNLOAD_PASS',len(payload),flush=True)
        (OUT/'gee_server_status.json').write_text(json.dumps(result,indent=2))
    try:
        tasks=ee.data.getTaskList();result['existing_tasks_by_state']={s:sum(t['state']==s for t in tasks) for s in sorted({t['state'] for t in tasks})}
    except ee.EEException as exc:
        if 'insufficient authentication scopes' not in str(exc):raise
        result['task_list_status']='ACCESS_TOKEN_SCOPE_INSUFFICIENT: ListOperations denied; actual native synchronous downloads verified'
        result['existing_tasks_by_state']='UNKNOWN; no task created or cancelled by this verification'
    result.update(status='PASS',credential_file_contents_logged=False,existing_tasks_cancelled=False,
                  credential_refresh='reuse already granted scopes; no credential file changes; explicit stored scopes caused invalid_scope',
                  actual_eecu='UNKNOWN: synchronous download API does not report actual billed EECU',verified_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
    (OUT/'gee_server_status.json').write_text(json.dumps(result,indent=2));print('GEE_SERVER_REAL_ACCESS_PASS',flush=True)

if __name__=='__main__':main()
