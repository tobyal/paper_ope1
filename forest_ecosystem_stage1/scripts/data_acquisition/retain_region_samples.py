"""Keep one native Level-1 reference per new forest region, reusable by streaming."""
import json
import rasterio
from common import *
from stream_stac import discover_year,read_item,get_window,window_key,local_asset
from verify_downloads import raster_info

def run():
    regions=json.loads((META/'pilot_regions.json').read_text())['regions'];records=[]
    for region in regions:
        desired='2003-07-20' if region['region_id']=='southeast' else '2003-01-01'
        for dataset in ['D3','D4']:
            items=discover_year(dataset,region,2003)
            matches=[]
            for x in items:
                if x['properties']['start_datetime'][:10]!=desired:continue
                try:get_window(x,region['bbox']);matches.append(x)
                except ValueError:continue
            if len(matches)!=1:raise ValueError('Representative region must have one actual native tile')
            item=matches[0]
            win=get_window(item,region['bbox']);raw,provenance,af,crs=read_item(dataset,item,window=win)
            for key,arr in raw.items():
                p=next(x for x in provenance if x['source_asset']==key);path=RAW/'representative_samples'/window_key(dataset,item,key,win)/(key+'.tif')
                existing=verified(path)
                if existing:records.append(existing);continue
                ensure_space(path,arr.nbytes);part=path.with_suffix('.tif.part')
                with rasterio.open(part,'w',driver='GTiff',width=arr.shape[1],height=arr.shape[0],count=1,dtype=arr.dtype,crs=crs,transform=af,nodata=p['raw_nodata'],compress='deflate') as dst:
                    dst.write(arr,1);dst.scales=(p['source_scale_metadata'],);dst.descriptions=(key,)
                with rasterio.open(part) as ds:
                    if not __import__('numpy').array_equal(ds.read(1),arr):raise ValueError('Representative raw window changed on write')
                os.replace(part,path)
                proof=p|dict(path=str(path),dataset=dataset,status='SAMPLE_VERIFIED',actual_bytes=path.stat().st_size,sha256=hash_file(path),raster=raster_info(path),retention='LEVEL_1_PERMANENT_REPRESENTATIVE',region=region['region_id'],no_resampling=True)
                save_json(path.with_suffix('.tif.verified.json'),proof);ledger(proof);records.append(proof)
            log('REPRESENTATIVE_REGION_RETAINED',region=region['region_id'],dataset=dataset,date=desired)
    save_json(META/'stage1b_representative_samples.json',records)

if __name__=='__main__':run()
