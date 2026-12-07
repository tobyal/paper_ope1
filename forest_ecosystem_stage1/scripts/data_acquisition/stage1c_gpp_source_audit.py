"""Geographic/year QA controls plus NASA same-version HDF access probe."""
import datetime as dt,hashlib,json,re,time
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
import numpy as np,pandas as pd
from affine import Affine
from pyproj import Transformer
from rasterio.windows import Window
import common
from common import ROOT,META,REPORT,save_json,hash_file,safe_error,get_json,request
from stage1c_stream import read_item
from native_quality_control import gpp

OUT=ROOT/'data/processed/final_research_dataset_v1/quality_control/gpp_source_audit'

def main():
    common.CFG['http_proxy']=None;common.HTTP_SESSION.trust_env=False
    OUT.mkdir(parents=True,exist_ok=True)
    grid=pd.read_parquet(META/'final_dataset_v1/spatial_grid_registry.parquet')
    points={'northeast':(128,44),'southeast':(118,28),'southwest':(103,27),'central':(112,33),'northwest':(85,44)}
    dates=['2013-01-01','2014-01-01','2014-07-12','2015-01-01'];records=[];selected_items=[]
    for name,(lon,lat) in points.items():
        chosen=grid.iloc[((grid.longitude-lon)**2+(grid.latitude-lat)**2).argmin()]
        lon=float(chosen.longitude);lat=float(chosen.latitude)
        for date in dates:
            label=name+'_'+date;proof=OUT/(label+'.json')
            if proof.exists():
                prior=json.loads(proof.read_text());records.append(prior);selected_items.append(prior['source_item']);continue
            catalog=get_json('https://planetarycomputer.microsoft.com/api/stac/v1/search',method='POST',payload={
                'collections':['modis-17A2HGF-061'],'bbox':[lon-.005,lat-.005,lon+.005,lat+.005],
                'datetime':date+'T00:00:00Z/'+date+'T23:59:59Z','query':{'platform':{'eq':'terra'}},'limit':100})
            items=catalog.get('features',[])
            if not items:raise ValueError('No actual source item for '+label)
            # Same tile/date production batches are all documented, latest chosen
            # by the MODIS filename production timestamp, never by QA outcomes.
            item=max(items,key=lambda x:x['id'].split('.')[-1])
            af=Affine(*item['properties']['proj:transform']);crs=item['properties']['proj:wkt2']
            x,y=Transformer.from_crs('EPSG:4326',crs,always_xy=True).transform(lon,lat);c,r=(~af)*(x,y)
            shape=item['properties']['proj:shape'];c0=max(0,min(int(c)-8,shape[1]-16));r0=max(0,min(int(r)-8,shape[0]-16))
            window=Window(c0,r0,16,16)
            raw,prov,_,_=read_item('D4',item,window=window);value,valid,qc=gpp(raw)
            np.savez_compressed(OUT/(label+'.npz'),**raw)
            record={'region':name,'grid_id':str(chosen.grid_id),'longitude':lon,'latitude':lat,'date':date,
                'source_item':item['id'],'production_batches_present':[i['id'] for i in items],
                'production_policy':'latest MODIS filename production timestamp independent of QA values',
                'window':list(window.flatten()),'pixel_count':valid.size,'valid_pixels':int(valid.sum()),
                'raw_gpp_histogram':{str(k):int(v) for k,v in zip(*np.unique(raw['Gpp_500m'],return_counts=True))},
                'raw_qc_histogram':{str(k):int(v) for k,v in zip(*np.unique(raw['Psn_QC_500m'],return_counts=True))},
                'qa':qc,'assets':prov,'raw_window_sha256':hash_file(OUT/(label+'.npz'))}
            save_json(proof,record);records.append(record);selected_items.append(item['id']);print('GPP_NATIVE_QA',name,date,int(valid.sum()),flush=True)
    # Public NASA catalogue search is unauthenticated. Probe the original HDF
    # body without using or requesting Earthdata passwords/tokens.
    nasa=[]
    for tile in ['h28v06','h27v04']:
        try:
            url='https://cmr.earthdata.nasa.gov/search/granules.json'
            response=request('GET',url,params={'short_name':'MOD17A2HGF','version':'061','temporal':'2014-01-01T00:00:00Z,2014-01-01T23:59:59Z',
              'producer_granule_id':'*'+tile+'*','options[producer_granule_id][pattern]':'true','page_size':20});response.raise_for_status()
            catalog=response.json();save_json(OUT/('NASA_CMR_'+tile+'.json'),catalog)
            entries=catalog.get('feed',{}).get('entry',[])
            if not entries:nasa.append({'tile':tile,'status':'NASA_CATALOG_NO_MATCH'});continue
            entry=max(entries,key=lambda e:e.get('producer_granule_id',e.get('title','')))
            links=[l['href'] for l in entry.get('links',[]) if l.get('href','').lower().endswith('.hdf') and l.get('href','').startswith('https://')]
            itemid=entry.get('producer_granule_id',entry.get('title'))
            if not links:nasa.append({'tile':tile,'status':'NO_PUBLIC_HDF_LINK','producer_granule_id':itemid});continue
            with request('GET',links[0],headers={'Range':'bytes=0-1023'},stream=True) as r:
                body=next(r.iter_content(1024),b'');final=urlsplit(r.url)
                auth=('urs.earthdata.nasa.gov'==final.hostname or r.status_code in [401,403] or b'<html' in body.lower())
                rec={'tile':tile,'producer_granule_id':itemid,'requested_source_url':links[0],
                     'http_status':r.status_code,'final_host':final.hostname,'content_type':r.headers.get('Content-Type'),
                     'content_range':r.headers.get('Content-Range'),'response_sample_bytes':len(body),
                     'status':'EARTHDATA_AUTH_REQUIRED' if auth else 'HDF_BODY_ACCESSIBLE' if body[:4]==b'\x0e\x03\x13\x01' else 'UNVERIFIED_RESPONSE',
                     'same_exact_batch_available_in_PC_probe':itemid.removesuffix('.hdf') in selected_items}
                nasa.append(rec)
        except Exception as exc:nasa.append({'tile':tile,'status':'NETWORK_OR_CATALOG_BLOCKED','error':safe_error(exc)})
    table=pd.DataFrame([{k:v for k,v in r.items() if k in ['region','grid_id','longitude','latitude','date','source_item','pixel_count','valid_pixels']} for r in records])
    table.to_csv(REPORT/'stage1c_gpp_geographic_quality.csv',index=False)
    summary={'status':'INVESTIGATED_SOURCE_GAP_RETAINED','native_windows':len(records),'regions':list(points),
        'qa_unchanged':True,'same_version_NASA_HDF':nasa,'quality_records':records,
        'scope_limit':'Fixed native windows diagnose source QA; they are not a nationwide estimate of missing area.',
        'conclusion_limit':'COG raw invalid values/QA are observed. Without a same-production original HDF pixel comparison, a COG distribution/conversion defect cannot be ruled out.',
        'repair':'No zero filling, no relaxed QA, no substitution of another GPP product.'}
    save_json(REPORT/'stage1c_gpp_source_investigation.json',summary)
    print('GPP_SOURCE_INVESTIGATION_WRITTEN',flush=True)

if __name__=='__main__':main()
