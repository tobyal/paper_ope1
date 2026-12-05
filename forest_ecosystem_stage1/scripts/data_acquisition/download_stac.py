"""Native COG windows, exact requested assets, multiple historical years; no resampling."""
import argparse,json,math
from urllib.parse import urlencode,urlsplit,urlunsplit,parse_qs
import numpy as np,rasterio
from affine import Affine
from pyproj import Transformer,CRS
from rasterio.windows import Window
from common import *
from verify_downloads import raster_info

ASSETS={'D3':['sur_refl_b01','sur_refl_b02','sur_refl_b03','sur_refl_qc_500m','sur_refl_state_500m','sur_refl_day_of_year'],'D4':['Gpp_500m','Psn_QC_500m'],'D8':['Burn_Date','QA']}
_SAS_CACHE={}

def signed_url(href):
    p=urlsplit(href);key=(p.netloc,p.path.split('/')[1]);old=_SAS_CACHE.get(key)
    if old and old[1]>datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(minutes=2):return urlunsplit((p.scheme,p.netloc,p.path,old[0],''))
    obj=get_json('https://planetarycomputer.microsoft.com/api/sas/v1/sign?'+urlencode({'href':href}));signed=obj['href'];q=urlsplit(signed).query;parts=parse_qs(q)
    if parts.get('sr')==['c'] and parts.get('se'):
        _SAS_CACHE[key]=(q,datetime.datetime.fromisoformat(parts['se'][0].replace('Z','+00:00')))
    return signed

def window_for_bbox(transform,crs,bbox,width,height):
    tr=Transformer.from_crs('EPSG:4326',crs,always_xy=True);w,s,e,n=bbox;t=np.linspace(0,1,17)
    xs=np.r_[w+(e-w)*t,np.full(17,e),e-(e-w)*t,np.full(17,w)];ys=np.r_[np.full(17,s),s+(n-s)*t,np.full(17,n),n-(n-s)*t]
    x,y=tr.transform(xs,ys);cols,rows=(~transform)*(x,y)
    c0=max(0,math.floor(min(cols)));c1=min(width,math.ceil(max(cols)));r0=max(0,math.floor(min(rows)));r1=min(height,math.ceil(max(rows)))
    if c1<=c0 or r1<=r0:raise ValueError('Requested region does not overlap source native tile')
    return Window(c0,r0,c1-c0,r1-r0)

def fetch_window(dataset,item,key,bbox=None):
    asset=item['assets'][key];native=Affine(*item['properties']['proj:transform'][:6]);height,width=item['properties']['proj:shape']
    requested=window_for_bbox(native,item['properties']['proj:wkt2'],bbox or CFG['pilot_bbox'],width,height)
    base=RAW/REGISTRY[dataset]['output']/item['id'];path=base/(key+'.tif');old=verified(path)
    if old and old.get('source_item')==item['id'] and old.get('source_asset')==key and old.get('native_window')==list(requested.flatten()):return old
    if path.exists():
        ident=hashlib.sha256(json.dumps({'item':item['id'],'asset':key,'window':list(requested.flatten()),'transform':list(native)[:6],'collection':item['collection']},sort_keys=True).encode()).hexdigest()[:24]
        path=base/('window_'+ident)/(key+'.tif');old=verified(path)
        if old and old.get('native_window')==list(requested.flatten()):return old
    href=asset['href'];url=signed_url(href);response=request('GET',url,headers={'Range':'bytes=0-16383'});response.raise_for_status()
    if response.status_code!=206:raise ValueError('COG server did not honor HTTP Range')
    full_bytes=int(response.headers['Content-Range'].split('/')[-1]);ensure_space(path,1024**2)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_PROXY=CFG['http_proxy'],GDAL_HTTP_TIMEOUT=90,GDAL_HTTP_MAX_RETRY=2,GDAL_HTTP_RETRY_DELAY=2,CPL_DEBUG=False):
        with rasterio.open(url) as src:
            expected=Affine(*item['properties']['proj:transform'][:6])
            if not np.allclose(list(src.transform)[:6],list(expected)[:6],rtol=0,atol=1e-6):raise ValueError('COG transform differs from STAC native transform')
            if abs(CRS(src.crs).ellipsoid.semi_major_metre-6371007.181)>0.01:raise ValueError('MODIS source sinusoidal sphere not verified')
            win=window_for_bbox(src.transform,src.crs,bbox or CFG['pilot_bbox'],src.width,src.height);raw=src.read(window=win)
            profile=src.profile.copy();profile.update(width=int(win.width),height=int(win.height),transform=src.window_transform(win),compress='deflate',tiled=False);profile.pop('blockxsize',None);profile.pop('blockysize',None)
            part=path.with_suffix('.tif.part')
            with rasterio.open(part,'w',**profile) as dst:
                dst.write(raw);dst.scales=src.scales;dst.offsets=src.offsets;dst.descriptions=(key,);dst.update_tags(**src.tags(),source_item=item['id'],source_asset=key,native_window='true',resampling='none')
                for i in range(1,src.count+1):dst.update_tags(i,**src.tags(i))
            # Exact native sample equality, including QC bit patterns and fill values.
            with rasterio.open(part) as check:
                if not np.array_equal(check.read(),raw):raise ValueError('Native raw values changed during window write')
            os.replace(part,path)
    actual=raster_info(path);proof={'dataset':dataset,'filename':path.name,'path':str(path),'status':'SAMPLE_VERIFIED','actual_bytes':path.stat().st_size,'sha256':hash_file(path),'checksum_verified':False,'source_url':href,'source_item':item['id'],'source_asset':key,'source_full_bytes':full_bytes,'http_range_status':response.status_code,'source_etag':response.headers.get('ETag'),'time':{k:v for k,v in item['properties'].items() if k in ['datetime','start_datetime','end_datetime','platform']},'asset_band_metadata':asset.get('raster:bands'),'native_window':list(win.flatten()),'raster':actual,'scale_application':'stored raw integer values; source raster and STAC scale both retained, no scaling applied','quality_bits_preserved':True}
    save_json(path.with_suffix('.tif.verified.json'),proof);ledger(proof);log('STAC_WINDOW_VERIFIED',dataset=dataset,item=item['id'],asset=key,bytes=proof['actual_bytes']);return proof

def run(dataset):
    proofs=[];errors=[]
    for year in CFG['pilot_years']:
        collection=json.loads((META/f'{dataset}_items_{year}.json').read_text(encoding='utf-8'));items=collection.get('features',[])
        if not items:errors.append({'year':year,'error':'No historical STAC items'});continue
        item=items[0]
        if dataset in ['D3','D4'] and item['properties'].get('platform')!='terra':raise ValueError('Wrong MODIS platform')
        for key in ASSETS[dataset]:
            if key not in item['assets']:raise ValueError('Required asset not present: '+key)
            try:proofs.append(fetch_window(dataset,item,key))
            except Exception as e:errors.append({'year':year,'asset':key,'error':safe_error(e)});log('STAC_ASSET_FAILED',dataset=dataset,**errors[-1])
    save_json(REPORT/f'{dataset}_pilot_validation.json',{'dataset':dataset,'status':'SAMPLE_VERIFIED' if len(proofs)==len(CFG['pilot_years'])*len(ASSETS[dataset]) else 'PARTIAL_DOWNLOADED' if proofs else 'NETWORK_BLOCKED','files':proofs,'errors':errors,'scope':'Native regional windows; not full historical/national coverage'})
    status(dataset,'SAMPLE_VERIFIED' if not errors and proofs else 'PARTIAL_DOWNLOADED' if proofs else 'NETWORK_BLOCKED',verified_files=len(proofs),sample_years=CFG['pilot_years'],errors=errors,scope='Native regional COG windows only')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',choices=list(ASSETS),required=True);a=p.parse_args();run(a.dataset)
