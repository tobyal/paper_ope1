"""Check old ERA5 stacks against live native source pixels without modifying old files."""
import json,datetime
import ee,numpy as np,rasterio
from common import *


def run():
    ee.Initialize(project=CFG['gee_project']);ee.data.setDeadline(120000)
    records=json.loads((META/'D2_reusable_external_files.json').read_text(encoding='utf-8'))
    native=json.loads((META/'gee_preflight.json').read_text(encoding='utf-8'))['datasets']['D2']['projection']
    features=[];checks=[]
    for record in records:
        with rasterio.open(record['path']) as ds:
            bands=record['bands_available'];start=datetime.date.fromisoformat(record['start']);end=datetime.date.fromisoformat(record['end_exclusive']);days=(end-start).days
            assert ds.count==days*len(bands)
            row,col=ds.height//2,ds.width//2;lon,lat=ds.xy(row,col)
            for index in [0,days-1]:
                date=start+datetime.timedelta(days=index);key=f'{Path(record["path"]).name}:{date}'
                image=ee.ImageCollection(REGISTRY['D2']['collection']).filterDate(str(date),str(date+datetime.timedelta(days=1))).first().select(REGISTRY['D2']['bands'])
                values=image.reduceRegion(ee.Reducer.first(),ee.Geometry.Point([lon,lat]),crs=native['crs'],crsTransform=native['transform'],maxPixels=64)
                features.append(ee.Feature(None,values.set('check_id',key)))
                for name in REGISTRY['D2']['bands']:
                    value=ds.read(index*len(bands)+bands.index(name)+1,window=rasterio.windows.Window(col,row,1,1)).item()
                    checks.append({'check_id':key,'variable':name,'raw_local_float32':float(value),'longitude':lon,'latitude':lat})
    response=ee.FeatureCollection(features).getInfo();source={x['properties']['check_id']:x['properties'] for x in response['features']}
    for check in checks:
        remote=source[check['check_id']].get(check['variable'])
        check['remote_value']=remote;check['equal_after_float32_export']=remote is not None and float(np.float32(remote))==check['raw_local_float32']
    passed=all(x['equal_after_float32_export'] for x in checks)
    save_json(REPORT/'external_era5_source_crosscheck.json',{'checked_utc':now(),'checks':checks,'values_checked':len(checks),'all_match':passed,'source_collection':REGISTRY['D2']['collection'],'batch_request_count_this_run':1,'old_files_modified':False,'actual_eecu':'UNKNOWN'})
    log('EXTERNAL_ERA5_SOURCE_CHECK',values=len(checks),all_match=passed)
    if not passed:raise ValueError('External ERA5 band/date ordering needs review; do not treat mismatched files as reusable')


if __name__=='__main__':run()
