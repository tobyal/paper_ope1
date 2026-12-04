"""Bounded official public downloads; never silently substitute research products."""
from pathlib import Path
import hashlib,json,datetime,time,traceback
from concurrent.futures import ThreadPoolExecutor
import requests

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/sources'
OUT.mkdir(parents=True,exist_ok=True)
PROXY={'http':'http://127.0.0.1:17892','https':'http://127.0.0.1:17892'}
manifest=[]

def fetch(name,url,path=None,max_bytes=20_000_000):
    path=Path(path) if path else OUT/name
    path.parent.mkdir(parents=True,exist_ok=True)
    record={'name':name,'url':url,'acquired_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'local_path':str(path.relative_to(ROOT))}
    try:
        r=requests.get(url,proxies=PROXY,timeout=(15,90),stream=True)
        record['http_status']=r.status_code
        r.raise_for_status()
        if int(r.headers.get('content-length',0))>max_bytes:
            raise ValueError('Bounded download exceeds allowed bytes')
        h=hashlib.sha256(); count=0
        with path.with_suffix(path.suffix+'.part').open('wb') as f:
            for b in r.iter_content(2**18):
                count+=len(b)
                if count>max_bytes: raise ValueError('Bounded download exceeded')
                f.write(b); h.update(b)
        path.with_suffix(path.suffix+'.part').replace(path)
        record.update(status='PASS',sha256=h.hexdigest(),bytes=count)
        print('PASS',name,count,flush=True)
    except Exception as e:
        record.update(status='FAILED',error=f'{type(e).__name__}: {e}')
        print('FAILED',name,record['error'],flush=True)
    manifest.append(record)
    (ROOT/'data/manifests/public_downloads.json').write_text(json.dumps(manifest,indent=2))
    return path if record['status']=='PASS' else None

SOURCES={
 'moirai_paper.pdf':'https://raw.githubusercontent.com/mlresearch/v235/main/assets/woo24a/woo24a.pdf',
 'tsrag_paper.pdf':'https://proceedings.neurips.cc/paper_files/paper/2025/file/eed25c037bc08afcbefab6f7a6b700e0-Paper-Conference.pdf',
 'doflow_paper.pdf':'https://proceedings.iclr.cc/paper_files/paper/2026/file/f2affea1fddbdf2e7b5542dac3614640-Paper-Conference.pdf',
 'e1.html':'https://www.sciopen.com/article/10.1016/j.fecs.2026.100462',
 'e3.html':'https://www.sciopen.com/article/10.1016/j.fecs.2026.100481',
 'e4.html':'https://www.sciopen.com/article/10.1016/j.fecs.2026.100520',
 'cvp_metadata.json':'https://nesdc.org.cn/api/sdoMetadata/672d67777e28174998e6324a',
 'cvp_files.json':'https://nesdc.org.cn/api/getFileListByResourceId?resourceId=672d67777e28174998e6324a&pageNum=10&curPage=1',
 'zenodo_alternative.json':'https://zenodo.org/api/records/15559086',
 'mod13q1.html':'https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD13Q1',
 'era5_land.html':'https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR',
 'srtm.html':'https://developers.google.com/earth-engine/datasets/catalog/USGS_SRTMGL1_003',
 'uni2ts_commit.json':'https://api.github.com/repos/SalesforceAIResearch/uni2ts/commits/main',
 'tsrag_commit.json':'https://api.github.com/repos/UConn-DSIS/TS-RAG/commits/main',
 'doflow_commit.json':'https://api.github.com/repos/StatFusion/DoFlow_Causal_Time_Series/commits/main',
 'uni2ts_license.txt':'https://raw.githubusercontent.com/SalesforceAIResearch/uni2ts/main/LICENSE.txt',
 'tsrag_readme.md':'https://raw.githubusercontent.com/UConn-DSIS/TS-RAG/main/README.md',
 'doflow_readme.md':'https://raw.githubusercontent.com/StatFusion/DoFlow_Causal_Time_Series/main/README.md',
 'ornl_products.json':'https://modis.ornl.gov/rst/api/v1/products',
 'ornl_bands.json':'https://modis.ornl.gov/rst/api/v1/MOD13Q1/bands',
 'ornl_dates.json':'https://modis.ornl.gov/rst/api/v1/MOD13Q1/dates?latitude=26.75&longitude=115.0667',
 'moirai_metadata.json':'https://huggingface.co/api/models/Salesforce/moirai-1.1-R-small',
}
if __name__=='__main__':
    (ROOT/'data/manifests').mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda item:fetch(*item),SOURCES.items()))
    meta=OUT/'moirai_metadata.json'
    if meta.is_file():
        m=json.loads(meta.read_text()); revision=m['sha']
        for filename in ['config.json','README.md','model.safetensors']:
            fetch('moirai_'+filename,f'https://huggingface.co/Salesforce/moirai-1.1-R-small/resolve/{revision}/{filename}',ROOT/'weights/moirai-1.1-R-small'/filename,max_bytes=150_000_000)
        (ROOT/'weights/moirai-1.1-R-small/revision.txt').write_text(revision)
    dates=OUT/'ornl_dates.json'
    bands=OUT/'ornl_bands.json'
    if dates.is_file() and bands.is_file():
        try:
            dd=json.loads(dates.read_text())['dates']
            eligible=[x for x in dd if '2005-06-01'<=x['calendar_date']<='2005-09-30']
            if eligible:
                # Public unclassified MODIS pixels only: insufficient for PF/NF inference.
                url=f"https://modis.ornl.gov/rst/api/v1/MOD13Q1/subset?latitude=26.75&longitude=115.0667&startDate={eligible[0]['modis_date']}&endDate={eligible[-1]['modis_date']}&kmAboveBelow=1&kmLeftRight=1"
                fetch('modis_public_micro_subset.json',url,ROOT/'data/raw/MOD13Q1_partial/subset_2005.json')
        except Exception:
            traceback.print_exc()
    print('ACQUISITION_FINISHED',flush=True)
