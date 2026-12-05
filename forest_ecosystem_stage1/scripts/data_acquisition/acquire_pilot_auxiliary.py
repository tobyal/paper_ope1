"""Only selected pilot support data; no new dataset, causal inference or training."""
import argparse,json,math,re,base64,time,calendar
import numpy as np,pandas as pd,rasterio
from rasterio.io import MemoryFile
from affine import Affine
from common import *
from forest_spatial_index import OUT,forest_pieces,native_weights,map_year,GRID_VERSION,AREA_VERSION
from build_research_dataset import grids_for
from stream_stac import discover_year,read_item,get_window
from download_stac import window_for_bbox
from aggregate_evi import targets_from_attributes
from processing_store import Store,identity,check_budget
from verify_downloads import raster_info

def static_tiles(regions):
    check_budget();srtm=json.loads((META/'D7_tiles.json').read_text());hansen=json.loads((META/'D9_tiles.json').read_text());selected=[]
    for dataset,items in [('D7',srtm),('D9',hansen)]:
        for item in items:
            if dataset=='D7':b=[item['west'],item['south'],item['west']+1,item['south']+1]
            else:b=[item['west'],item['north']-10,item['west']+10,item['north']]
            overlap=[r['region_id'] for r in regions if b[0]<r['bbox'][2] and b[2]>r['bbox'][0] and b[1]<r['bbox'][3] and b[3]>r['bbox'][1]]
            if not overlap:continue
            row=item|dict(required=True,regions=overlap,selection='actual selected CVP forest research region intersection')
            try:
                if dataset=='D9' and not row.get('checksum'):
                    response=request('HEAD',row['url']);response.raise_for_status();row['expected_bytes']=int(response.headers['Content-Length'])
                    m=re.search(r'(?:^|,\s*)md5=([^,]+)',response.headers.get('x-goog-hash',''))
                    if m:row['checksum']='md5:'+base64.b64decode(m[1]).hex()
                proof=download(row);proof.update(status='SAMPLE_VERIFIED',raster=raster_info(row['path']));save_json(Path(row['path']).with_suffix('.tif.verified.json'),proof);ledger(proof);row['verified']=True
            except Exception as error:row.update(verified=False,error=safe_error(error))
            selected.append(row)
    save_json(META/'stage1b_static_pilot_manifest.json',selected)

def landcover(regions):
    import ee
    ee.Initialize(project=CFG['gee_project']);ee.data.setDeadline(120000);store=Store();pre=json.loads((META/'gee_preflight.json').read_text())['datasets']['D6']['projection'];af=Affine(*pre['transform']);crs='+proj=sinu +a=6371007.181 +b=6371007.181 +lon_0=0 +units=m'
    for region in regions:
        grids=grids_for(region);win=window_for_bbox(af,crs,region['bbox'],86400,43200);local=af*Affine.translation(win.col_off,win.row_off)
        for year in range(2003,2021):
            fy=map_year(year);sig=dict(dataset='D6',region=region['region_id'],year=year,collection=REGISTRY['D6']['collection'],window=list(win.flatten()),grid_version=GRID_VERSION,forest_map_year=fy,version='categorical-area-proportion-v1',code_sha256=hash_file(__file__))
            sig.update(grids=region['grid_ids'],forest_map_sha256=hash_file(RAW/f'forest_type_cvp/{fy}pnf.tif'),area_method=AREA_VERSION,spatial_code_sha256=hash_file(ROOT/'scripts/data_acquisition/forest_spatial_index.py'),aggregate_code_sha256=hash_file(ROOT/'scripts/data_acquisition/aggregate_evi.py'))
            if store.cached(sig):continue
            try:
                image=ee.ImageCollection(REGISTRY['D6']['collection']).filterDate(f'{year}-01-01',f'{year+1}-01-01').first().select(['LC_Type1','QC']).toUint16().unmask(65535,False)
                url=image.getDownloadURL(dict(name=f'LC_{region["region_id"]}_{year}',crs=pre['crs'],crs_transform=list(local)[:6],dimensions=[int(win.width),int(win.height)],format='GEO_TIFF'))
                response=request('GET',url);response.raise_for_status();payload=response.content
                with MemoryFile(payload) as mem:
                    with mem.open() as ds:
                        if ds.count!=2 or ds.shape!=(int(win.height),int(win.width)) or not np.allclose(list(ds.transform)[:6],list(local)[:6],rtol=0,atol=1e-6):raise ValueError('Landcover native geometry mismatch')
                        raw=ds.read()
                lc,qc=raw;valid=(lc>=1)&(lc<=17)&(qc<=9)&~np.isin(qc,[1,3]);weights,index=native_weights(grids,fy,local,crs,lc.shape);_,attrs=forest_pieces(grids,fy);rows=[]
                for target in targets_from_attributes(attrs):
                    w=weights[(weights.grid_id==target['grid_id'])&(weights.forest_type==target['forest_type'])];p=w.pixel_index.to_numpy(int);a=w.area_m2.to_numpy();good=valid.ravel()[p];va=float(a[good].sum());row=target|dict(date=f'{year}-01-01',classified_valid_area_m2=va,unknown_area_m2=target['target_area_m2']-va)
                    for code in range(1,18):
                        ar=float(a[good&(lc.ravel()[p]==code)].sum());row[f'lc_{code}_area_m2']=ar;row[f'lc_{code}_share_of_valid_area']=ar/va if va else np.nan
                    rows.append(row)
                store.save(sig,pd.DataFrame(rows),dict(collection=REGISTRY['D6']['collection'],source_year=year,export_sha256=hashlib.sha256(payload).hexdigest(),network_payload_bytes=len(payload),native_affine=list(local)[:6],authoritative_native_crs=crs,qa_source='https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD12Q1',qc_histogram={int(k):int(v) for k,v in zip(*np.unique(qc,return_counts=True))},spatial_index=index,class_codes_not_averaged=True));store.export();log('LANDCOVER_STRUCTURED_YEAR',region=region['region_id'],year=year)
            except Exception as error:store.failure(sig,error);store.export();log('LANDCOVER_FAILED',year=year,region=region['region_id'],error=safe_error(error))

def burned(regions):
    store=Store();failures=0
    for region in regions:
        grids=grids_for(region)
        for year in range(2000,2021):
            fy=map_year(year);_,attrs=forest_pieces(grids,fy);targets=targets_from_attributes(attrs);items=discover_year('D8',region,year)
            for item in items:
                date=item['properties']['start_datetime'][:10]
                if date[:4]!=str(year) or date<'2000-11-01':continue
                try:win=get_window(item,region['bbox'])
                except ValueError:continue
                sig=dict(dataset='D8',region=region['region_id'],year=year,date=date,source_item=item['id'],window=list(win.flatten()),grid_version=GRID_VERSION,forest_map_year=fy,version='burn-area-valid-full-month-v1',code_sha256=hash_file(__file__))
                sig.update(grids=region['grid_ids'],forest_map_sha256=hash_file(RAW/f'forest_type_cvp/{fy}pnf.tif'),area_method=AREA_VERSION,spatial_code_sha256=hash_file(ROOT/'scripts/data_acquisition/forest_spatial_index.py'),aggregate_code_sha256=hash_file(ROOT/'scripts/data_acquisition/aggregate_evi.py'))
                if store.cached(sig):continue
                try:
                    raw,provenance,af,crs=read_item('D8',item,window=win);day=raw['Burn_Date'];qa=raw['QA'];valid=(day>=0)&(day<=(366 if calendar.isleap(year) else 365))&((qa&1)==1)&((qa&2)==2)&((qa&4)==0)&((qa>>5)==0)
                    weights,index=native_weights(grids,fy,af,crs,day.shape);rows=[]
                    for target in targets:
                        w=weights[(weights.grid_id==target['grid_id'])&(weights.forest_type==target['forest_type'])];p=w.pixel_index.to_numpy(int);a=w.area_m2.to_numpy();good=valid.ravel()[p];burn=good&(day.ravel()[p]>0);va=float(a[good].sum());ba=float(a[burn].sum());d=day.ravel()[p[burn]]
                        rows.append(target|dict(date=date,valid_observed_area_m2=va,burned_forest_area_m2=ba if va else np.nan,burned_fraction_of_valid_forest=ba/va if va else np.nan,unobserved_or_shortened_area_m2=target['target_area_m2']-va,burn_doy_min=int(d.min()) if len(d) else None,burn_doy_max=int(d.max()) if len(d) else None,qa_rejected_pixel_count=int((~good).sum())))
                    store.save(sig,pd.DataFrame(rows),dict(assets=provenance,spatial_index=index,network_payload_bytes=sum(x['network_payload_bytes'] for x in provenance),qa_source='https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD64A1',qa_definition='land, valid data, full mapping month, no special unburned condition',missing_is_not_unburned=True,qa_histogram={int(k):int(v) for k,v in zip(*np.unique(qa,return_counts=True))}));store.export();failures=0;log('BURN_STRUCTURED_MONTH',region=region['region_id'],date=date)
                except Exception as error:
                    store.failure(sig,error);store.export();failures+=1;log('BURN_STRUCTURED_FAILED',region=region['region_id'],date=date,error=safe_error(error))
                    if failures>=3:return

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['static','landcover','burned'],required=True);args=p.parse_args();regions=json.loads((META/'pilot_regions.json').read_text())['regions']
    with process_lock(META/f'.aux-{args.mode}.lock',timeout=1):{'static':static_tiles,'landcover':landcover,'burned':burned}[args.mode](regions)
