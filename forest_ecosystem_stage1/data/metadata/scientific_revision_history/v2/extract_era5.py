"""One native ERA5 value per grid/day; both forest groups share this climate."""
import io,json,datetime as dt,time
import numpy as np,pandas as pd,rasterio
from rasterio.io import MemoryFile
from affine import Affine
from common import *
from forest_spatial_index import ERA,GRID_VERSION,OUT
from processing_store import Store,code_version,check_budget

def run(regions,years=range(1981,2021)):
    import ee
    ee.Initialize(project=CFG['gee_project']);ee.data.setDeadline(120000);ee.data.setDefaultWorkloadTag('forest-stage1b-stream')
    store=Store();spec=REGISTRY['D2'];bands=spec['bands'];failures=0;version=code_version()
    for region in regions:
        for year in years:
            check_budget()
            sig=dict(dataset='D2',region=region['region_id'],year=year,collection=spec['collection'],bands=bands,grid_version=GRID_VERSION,grids=region['grid_ids'],code_version=version,storage='native_double_daily_no_forest_duplication_v1')
            if store.cached(sig):continue
            started=time.monotonic()
            try:
                collection=ee.ImageCollection(spec['collection']).filterDate(f'{year}-01-01',f'{year+1}-01-01').sort('system:time_start').select(bands)
                info=ee.Dictionary({'dates':collection.aggregate_array('system:time_start'),'projection':collection.first().select(bands[0]).projection()}).getInfo()
                dates=pd.to_datetime(info['dates'],unit='ms').strftime('%Y-%m-%d').tolist();expected=pd.date_range(f'{year}-01-01',f'{year}-12-31').strftime('%Y-%m-%d').tolist()
                if dates!=expected:raise ValueError('ERA5 source calendar has missing, duplicate or unordered dates')
                if info['projection']['crs']!='EPSG:4326' or not np.allclose(info['projection']['transform'],list(ERA)[:6],rtol=0,atol=1e-10):raise ValueError('Native ERA5 projection changed')
                for offset in range(0,len(dates),128):
                    chunk_dates=dates[offset:offset+128]
                    chunk_sig=sig|dict(chunk_start=chunk_dates[0],chunk_end=chunk_dates[-1],maximum_bands=896)
                    if store.cached(chunk_sig):continue
                    af=ERA*Affine.translation(region['grid_col_start'],region['grid_row_start']);h=region['height'];w=region['width']
                    image=collection.filterDate(chunk_dates[0],str(pd.Timestamp(chunk_dates[-1])+pd.Timedelta(days=1))[:10]).toBands().toDouble().unmask(-9999,False)
                    url=image.getDownloadURL(dict(name=f'era5_{region["region_id"]}_{year}',crs='EPSG:4326',crs_transform=list(af)[:6],dimensions=[w,h],format='GEO_TIFF'))
                    response=request('GET',url);response.raise_for_status();payload=response.content
                    with MemoryFile(payload) as memory:
                        with memory.open() as ds:
                            if ds.shape!=(h,w) or ds.count!=len(chunk_dates)*len(bands) or not np.allclose(list(ds.transform)[:6],list(af)[:6],rtol=0,atol=1e-8):raise ValueError('ERA5 exported geometry/bands mismatch')
                            raw=ds.read().reshape(len(chunk_dates),len(bands),h*w)
                    raw=np.where(raw==-9999,np.nan,raw)
                    rows=[]
                    for i,date in enumerate(chunk_dates):
                        for j,gid in enumerate(region['grid_ids']):rows.append(dict(grid_id=gid,date=date,**{band:raw[i,k,j] for k,band in enumerate(bands)}))
                    frame=pd.DataFrame(rows)
                    provenance=dict(collection=spec['collection'],dates=chunk_dates,bands=bands,native_affine=list(af)[:6],native_crs='EPSG:4326',export_dtype='float64',export_sha256=hashlib.sha256(payload).hexdigest(),network_payload_bytes=len(payload),network_scope='GEE GeoTIFF response only; auth/control traffic excluded',temporary_peak_disk_bytes=0,actual_eecu='UNKNOWN: no per-request billed EECU exposed by getDownloadURL',source_masks_preserved_as_null=True,shared_climate=True,root_zone_forest_specific_measurement=False,runtime_seconds=time.monotonic()-started,invalid_values=int(np.isnan(raw).sum()))
                    store.save(chunk_sig,frame,provenance);store.export();failures=0
                    log('ERA5_STRUCTURED_YEAR',region=region['region_id'],year=year,days=len(chunk_dates),rows=len(frame),network_bytes=len(payload))
            except Exception as error:
                store.failure(sig,error);store.export();failures+=1;log('ERA5_STRUCTURED_FAILED',region=region['region_id'],year=year,error=safe_error(error))
                if failures>=3:return

if __name__=='__main__':
    regions=json.loads((META/'pilot_regions.json').read_text())['regions'];run(regions)
