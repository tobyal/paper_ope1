"""Small native-resolution samples and explicit national/month plans. No batch training."""
import argparse,json,math
import numpy as np,rasterio,pandas as pd
from affine import Affine
from pyproj import Transformer
from common import *
from verify_downloads import raster_info

def run(dataset):
    import ee
    ee.Initialize(project=CFG['gee_project']);ee.data.setDeadline(120000);ee.data.setDefaultWorkloadTag('forest-stage1-pilot')
    active=[t for t in ee.data.getTaskList() if t['state'] in ['READY','RUNNING']]
    if active:raise RuntimeError('Existing GEE batch tasks active; retain pilot plan and retry when idle')
    spec=REGISTRY[dataset];pre=json.loads((META/'gee_preflight.json').read_text(encoding='utf-8'))['datasets'][dataset]['projection'];af=Affine(*pre['transform'])
    years=[2003] if dataset=='D2' else CFG['pilot_years'];proofs=[]
    for year in years:
        start=f'{year}-07-01' if dataset=='D2' else f'{year}-01-01';end=f'{year}-07-08' if dataset=='D2' else f'{year+1}-01-01'
        collection=ee.ImageCollection(spec['collection']).filterDate(start,end).sort('system:time_start').select(spec['bands']);dates=collection.aggregate_array('system:time_start').getInfo()
        if len(dates)!=(7 if dataset=='D2' else 1):raise ValueError('GEE pilot source date count unexpected')
        lon,lat=118.8,28.6
        if dataset=='D2':x,y=lon,lat;size=10
        else:x,y=Transformer.from_crs('EPSG:4326','+proj=sinu +a=6371007.181 +b=6371007.181 +lon_0=0 +units=m',always_xy=True).transform(lon,lat);size=48
        col,row=(~af)*(x,y);transform=af*Affine.translation(math.floor(col)-size//2,math.floor(row)-size//2)
        name=f'{dataset}_{year}_native_pilot.tif';path=RAW/spec['output']/name
        old=verified(path)
        if old:proofs.append(old);continue
        image=collection.toBands().toFloat().unmask(-9999,False) if dataset=='D2' else ee.Image(collection.first()).toUint16().unmask(65535,False)
        url=image.getDownloadURL({'name':name[:-4],'crs':pre['crs'],'crs_transform':list(transform)[:6],'dimensions':[size,size],'format':'GEO_TIFF'})
        item={'dataset':dataset,'filename':name,'path':str(path),'url':url,'expected_bytes':None,'source_collection':spec['collection'],'bands':spec['bands'],'source_dates_ms':dates,'year':year,'status':'MANIFEST_READY'}
        proof=download(item)
        with rasterio.open(path,'r+') as ds:
            if ds.width!=size or ds.height!=size or ds.count!=len(spec['bands'])*len(dates):raise ValueError('GEE sample shape mismatch')
            if not np.allclose(list(ds.transform)[:6],list(transform)[:6],rtol=0,atol=1e-8):raise ValueError('GEE native affine changed')
            ds.nodata=-9999 if dataset=='D2' else 65535
            ds.update_tags(source_collection=spec['collection'],native_resolution='true',resampling='none')
            for i in range(ds.count):ds.set_band_description(i+1,str(pd.to_datetime(dates[i//len(spec['bands'])],unit='ms').date())+'_'+spec['bands'][i%len(spec['bands'])])
        proof.update(status='SAMPLE_VERIFIED',sha256=hash_file(path),actual_bytes=path.stat().st_size,raster=raster_info(path),source_url='https://earthengine.googleapis.com/',actual_eecu='UNKNOWN',no_resampling=True,export_fill_value=-9999 if dataset=='D2' else 65535,native_projection=pre)
        # Expiring download URLs are neither credentials nor reproducible source identifiers; omit them.
        proof.pop('url',None);save_json(path.with_suffix('.tif.verified.json'),proof);ledger(proof);proofs.append(proof)
    save_json(REPORT/f'{dataset}_pilot_validation.json',{'status':'SAMPLE_VERIFIED','files':proofs,'scope':'native geographic window; no national completeness claim'})
    if dataset=='D2':
        w,s,e,n=CFG['discovery_bbox'];months=list(pd.date_range('1981-01-01','2020-12-01',freq='MS'));tiles=[]
        for c0 in range(math.floor((w+180.05)/.1),math.ceil((e+180.05)/.1),160):
            for r0 in range(math.floor((90.05-n)/.1),math.ceil((90.05-s)/.1),160):tiles.append([c0,r0,min(160,math.ceil((e+180.05)/.1)-c0),min(160,math.ceil((90.05-s)/.1)-r0)])
        estimate=sum(t[2]*t[3] for t in tiles)*14610*7*4
        save_json(META/'D2_regional_download_plan.json',{'status':'MANIFEST_READY','years':[1981,2020],'months':len(months),'spatial_tiles':tiles,'jobs':len(tiles)*len(months),'maximum_bands_per_job':31*7,'maximum_uncompressed_job_bytes':160*160*31*7*4,'envelope_uncompressed_bytes':estimate,'filter_required':'Clip jobs to verified China D1 footprint before full mode; envelope is not an administrative boundary','native_projection':pre,'no_task_submitted':True})
    status(dataset,'SAMPLE_VERIFIED',verified_files=len(proofs),actual_eecu='UNKNOWN',scope='Native pilot only; full period pending')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',choices=['D2','D6'],required=True);a=p.parse_args()
    try:run(a.dataset)
    except Exception as e:status(a.dataset,'AUTH_REQUIRED' if any(k in str(e).lower() for k in ['credential','authenticate','invalid_grant']) else 'NETWORK_BLOCKED',error=safe_error(e));raise
