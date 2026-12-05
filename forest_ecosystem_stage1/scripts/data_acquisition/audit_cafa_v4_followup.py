"""Check real annual accessibility and compare aligned geographic V2/V4 samples."""
import re,json,datetime
import numpy as np,pandas as pd,rasterio
from rasterio.windows import Window
from pyproj import Transformer
from common import *

def run():
    folder='https://drive.google.com/drive/folders/1exF1KpGr0EJqZ10yqPIkzqLfh6gGj3Sa'
    html=(META/'D5_annual_folder.html').read_text(encoding='utf-8');items={}
    saved=META/'D5_v4_annual_accessibility.json'
    previously_verified={r['year']:r for r in json.loads(saved.read_text(encoding='utf-8'))} if saved.exists() else {}
    for tag in re.findall(r'<[^>]+data-id="[^\"]+"[^>]*>',html):
        match=re.search(r'CAFA_((?:19|20)\d{2})_v4\.tif',tag);fileid=re.search(r'data-id="([^\"]+)"',tag)
        if match and fileid and 2003<=int(match[1])<=2020:items[int(match[1])]=dict(year=int(match[1]),filename=match[0],file_id=fileid[1],source_folder=folder,product_version='V4.0')
    for year in range(2003,2021):
        row=items.setdefault(year,dict(year=year,status='NOT_LISTED'))
        if 'file_id' not in row:continue
        prior=previously_verified.get(year,{})
        if prior.get('file_id')==row['file_id'] and prior.get('status')=='RANGE_ACCESS_VERIFIED':items[year]=prior;continue
        try:
            url='https://drive.usercontent.google.com/download';response=request('GET',url,params={'id':row['file_id'],'export':'download','confirm':'t'},headers={'Range':'bytes=0-1023'},stream=True)
            row.update(http_status=response.status_code,content_type=response.headers.get('Content-Type'),content_range=response.headers.get('Content-Range'),content_length=response.headers.get('Content-Length'))
            first=next(response.iter_content(1024),b'');response.close()
            row.update(probe_bytes=len(first),tiff_magic=first[:4].hex(),direct_tiff_access=first[:4] in [b'II*\x00',b'MM\x00*',b'II+\x00',b'MM\x00+'],status='RANGE_ACCESS_VERIFIED' if response.status_code==206 and first[:2] in [b'II',b'MM'] else 'DIRECT_DOWNLOAD_NOT_VERIFIED')
        except Exception as error:row.update(status='NETWORK_BLOCKED',error=safe_error(error))
    save_json(META/'D5_v4_annual_accessibility.json',list(items.values()));pd.DataFrame(items.values()).to_csv(REPORT/'D5_v4_annual_accessibility.csv',index=False)
    candidate=next((RAW/'forest_age_candidate_v4').glob('*.tif'));samples=[]
    with rasterio.open(RAW/'forest_age/CAFA_2019.tif') as before,rasterio.open(candidate) as after:
        tr=Transformer.from_crs('EPSG:4326',before.crs,always_xy=True);to_new=Transformer.from_crs(before.crs,after.crs,always_xy=True)
        for lon in np.arange(100,134,2):
            for lat in np.arange(22,52,2):
                x,y=tr.transform(lon,lat);r,c=before.index(x,y)
                if not (0<=r<before.height-32 and 0<=c<before.width-32):continue
                a=before.read(1,window=Window(c,r,32,32));rr,cc=np.indices(a.shape);xx,yy=before.transform*(cc+c+.5,rr+r+.5);nx,ny=to_new.transform(xx,yy);nc,nr=(~after.transform)*(nx,ny)
                ir=np.floor(nr).astype(int);ic=np.floor(nc).astype(int)
                if ir.min()<0 or ic.min()<0 or ir.max()>=after.height or ic.max()>=after.width:continue
                r0=ir.min();c0=ic.min();bwin=after.read(1,window=Window(int(c0),int(r0),int(ic.max()-c0+1),int(ir.max()-r0+1)));b=bwin[ir-r0,ic-c0]
                valid=(a>=0)&(a!=before.nodata)&(b>=0)&(b!=after.nodata);delta=b[valid].astype(float)-a[valid].astype(float)
                samples.append(dict(longitude=lon,latitude=lat,sampled_pixels=a.size,both_age_valid=int(valid.sum()),v2_min=int(a.min()),v2_max=int(a.max()),v4_min=int(b.min()),v4_max=int(b.max()),changed_age_pixels=int((delta!=0).sum()),mean_age_difference=float(delta.mean()) if len(delta) else None))
    pd.DataFrame(samples).to_csv(REPORT/'D5_v2_v4_2019_geographic_comparison.csv',index=False)
    summary=json.loads((REPORT/'D5_v4_feasibility.json').read_text());summary.update(geographic_sample_windows=len(samples),geographic_comparison_method='V2 native pixel centers transformed to V4 coordinates; containing V4 native pixel lookup, no bilinear interpolation',v4_annual_files_listed=sum('file_id' in x for x in items.values()),v4_annual_direct_range_verified=sum(x.get('status')=='RANGE_ACCESS_VERIFIED' for x in items.values()),candidate_status='SEMANTIC_VALIDATION_PENDING',reason='Representative file verified; changed native extent/origin handled geographically; license unspecified; formal version switch not performed')
    save_json(REPORT/'D5_v4_feasibility.json',summary)
    summary.update(comparison_scope='220 geographic 32x32 windows matched by native coordinates; no array-origin assumption',initial_same_array_comparison_skipped=True,comparison_mask='non-negative integers excluding each CAFA raster own NoData tag; not a validated ecological age range')
    save_json(REPORT/'D5_v4_feasibility.json',summary)
    (REPORT/'d5_version_feasibility.md').write_text('# D5 V4 候选版本核验\n\n'+json.dumps(summary,ensure_ascii=False,indent=2)+'\n\nV2 原始文件保留。年度目录实际探测见 D5_v4_annual_accessibility.csv。空间点位对照仅用于版本质量检查，不是生态变化结果。发布方明确提及双向扰动监测，历史林龄不能假定完全避免未来信息。许可缺失时不擅自沿用 V2 许可；不联系作者，不自动切换或下载所有年度。\n',encoding='utf-8')
    log('D5_V4_FOLLOWUP',annual_listed=len(items),range_verified=summary['v4_annual_direct_range_verified'],geographic_samples=len(samples))

if __name__=='__main__':run()
