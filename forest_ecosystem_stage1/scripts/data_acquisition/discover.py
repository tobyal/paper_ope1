"""Inspect real APIs without assuming filenames, asset names, or category codes."""
import concurrent.futures,os,json,re,shutil,sys
from pathlib import Path
from common import *

STAC='https://planetarycomputer.microsoft.com/api/stac/v1'

def discovery(dataset):
    spec=REGISTRY[dataset]
    if dataset=='D1_legacy' or not spec.get('active',True):raise ValueError('Deprecated dataset discovery/download is disabled')
    if dataset=='D1':
        from migrate_cvp import run
        return run()
    try:
        if dataset in ['D5','D10']:
            obj=get_json(spec['source']);save_json(META/f'{dataset}_source.json',obj)
            files=[]
            for f in obj.get('files',[]):
                name=f.get('key',f.get('name'));url=f.get('download_url') or f.get('links',{}).get('self');size=f.get('size',f.get('filesize'));checksum=f.get('checksum') or ('md5:'+f['computed_md5'] if f.get('computed_md5') else None)
                year=re.search(r'(19|20)\d{2}',name or '')
                keep=name in [f'TROPOMI_ANN_dcSIF_0d05deg_8day_{y}.nc' for y in [2018,2019,2020]] if dataset=='D10' else name=='CAFA_2019.tif'
                files.append({'dataset':dataset,'filename':name,'year':int(year.group()) if year else None,'expected_bytes':size,'url':url,'checksum':checksum,'required':keep,'path':str(RAW/spec['output']/name),'status':'MANIFEST_READY'})
            save_json(META/f'{dataset}_files.json',files)
            for f in files:ledger(f)
            status(dataset,'MANIFEST_READY',files=len(files),required_files=sum(x['required'] for x in files),required_bytes=sum(int(x['expected_bytes'] or 0) for x in files if x['required']),title=obj.get('title',obj.get('metadata',{}).get('title')),description=obj.get('description',obj.get('metadata',{}).get('description')))
        elif dataset in ['D3','D4','D8']:
            col=get_json(STAC+'/collections/'+spec['collection']);save_json(META/f'{dataset}_collection.json',col);summaries=[]
            for year in CFG['pilot_years']:
                query={'collections':[spec['collection']],'bbox':CFG['pilot_bbox'],'datetime':f'{year}-07-01T00:00:00Z/{year}-07-31T23:59:59Z','limit':2}
                if dataset!='D8':query['query']={'platform':{'eq':'terra'}}
                data=get_json(STAC+'/search',method='POST',payload=query);save_json(META/f'{dataset}_items_{year}.json',data)
                summaries.append({'year':year,'returned_items':len(data.get('features',[])),'item_ids':[f['id'] for f in data.get('features',[])],'asset_keys':list(data.get('features',[{}])[0].get('assets',{})) if data.get('features') else []})
            save_json(META/f'{dataset}_historical_probe.json',summaries)
            status(dataset,'METADATA_VERIFIED' if any(x['returned_items'] for x in summaries) else 'SOURCE_UNAVAILABLE',historical_queries=summaries,license=col.get('license'),note='Asset access and actual raster validation still required')
        elif dataset=='D9':
            r=request('GET',spec['source']);r.raise_for_status();(META/'D9_download_page.html').write_text(r.text,encoding='utf-8');status(dataset,'METADATA_VERIFIED',source=spec['source'],html_bytes=len(r.content))
        elif dataset=='D7':
            r=request('GET',spec['source'],params={'list-type':'2','prefix':spec['prefix'],'max-keys':5});r.raise_for_status();(META/'D7_bucket_probe.xml').write_text(r.text,encoding='utf-8');status(dataset,'METADATA_VERIFIED',source=spec['source'],access='anonymous S3 list')
    except Exception as e:
        state='SOURCE_UNAVAILABLE' if getattr(getattr(e,'response',None),'status_code',None)==404 else 'NETWORK_BLOCKED';status(dataset,state,error=safe_error(e))

def environment():
    names=['EARTHDATA_TOKEN','EARTHDATA_USERNAME','EARTHDATA_PASSWORD','NASA_TOKEN','LAADS_TOKEN','LAADS_TOKEN','PC_SDK_SUBSCRIPTION_KEY']
    auth={'environment_variable_presence':{n:bool(os.environ.get(n)) for n in set(names)},'netrc_exists':any((Path.home()/p).exists() for p in ['.netrc','_netrc']),'earthengine_credentials_exist':(Path.home()/'.config/earthengine/credentials').exists(),'secret_values_read_or_logged':False}
    disks={p:{'total':shutil.disk_usage(p).total,'free':shutil.disk_usage(p).free} for p in ['E:/','F:/']};save_json(META/'environment_audit.json',{'checked_utc':now(),'python':sys.version,'executable':sys.executable,'auth':auth,'disks':disks,'raw_link_target':str(RAW.resolve()),'old_project_is_read_only':True})
    import ee
    try:
        ee.Initialize(project=CFG['gee_project']);ee.data.setDeadline(60000)
        objects={}
        for key in ['D2','D6']:
            c=ee.ImageCollection(REGISTRY[key]['collection']);year=2020;part=c.filterDate('2020-01-01','2021-01-01')
            objects[key]=ee.Dictionary({'count_2020':part.size(),'bands':part.first().bandNames(),'projection':part.first().select(REGISTRY[key]['bands'][0]).projection()})
        check=ee.Dictionary(objects).getInfo();save_json(META/'gee_preflight.json',{'status':'METADATA_VERIFIED','project':CFG['gee_project'],'datasets':check,'existing_tasks':[{'id':t['id'],'state':t['state']} for t in ee.data.getTaskList() if t['state'] in ['READY','RUNNING']]})
        for key in ['D2','D6']:status(key,'METADATA_VERIFIED',project=CFG['gee_project'],**check[key])
    except Exception as e:
        for key in ['D2','D6']:status(key,'AUTH_REQUIRED' if any(x in str(e).lower() for x in ['auth','credential','token']) else 'NETWORK_BLOCKED',error=safe_error(e))

if __name__=='__main__':
    shutil.copyfile(ROOT/'configs/dataset_registry.yaml',META/'dataset_registry.yaml');environment()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(discovery,['D1','D4','D3','D5','D7','D8','D9','D10']))
