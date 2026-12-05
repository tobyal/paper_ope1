"""Acquire only the 2019 CAFA V4 candidate; never replace the active V2 product."""
import json,zipfile,shutil,collections
import numpy as np,pandas as pd,rasterio
from rasterio.windows import Window
from common import *
from verify_downloads import raster_info

def run():
    source=get_json('https://api.figshare.com/v2/articles/24464170/versions/5');save_json(META/'D5_v4_source_stage1b.json',source)
    if 'Version 4.0' not in source.get('description',''):raise ValueError('Requested CAFA V4 scientific version not identified')
    file=next(x for x in source['files'] if x['name']=='CAFA_2019_v4.zip');folder=RAW/'forest_age_candidate_v4';path=folder/file['name']
    item={'dataset':'D5_candidate_v4','product_version':'CAFA V4.0','figshare_record_version':5,'year':2019,'path':str(path),'url':file['download_url'],'expected_bytes':file['size'],'checksum':'md5:'+file['computed_md5'],'required':True,'scope':'candidate 2019 only; active D5 remains V2.0'}
    save_json(META/'D5_v4_selected_file.json',item);proof=download(item)
    with zipfile.ZipFile(path) as archive:
        members=archive.infolist();save_json(META/'D5_v4_archive_members.json',[{'filename':x.filename,'bytes':x.file_size,'CRC32':x.CRC} for x in members])
        ensure_space(folder/'placeholder',sum(x.file_size for x in members));tifs=[]
        for member in members:
            if member.is_dir():continue
            relative=Path(member.filename)
            if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe CAFA archive member')
            output=folder/relative.name
            if output.suffix.lower() not in ['.tif','.tiff']:
                with archive.open(member) as stream:
                    for block in iter(lambda:stream.read(1024**2),b''):pass
                continue
            if not output.exists():
                part=output.with_suffix(output.suffix+'.part')
                with archive.open(member) as src,part.open('wb') as dst:shutil.copyfileobj(src,dst,8*1024**2)
                os.replace(part,output)
            elif output.stat().st_size!=member.file_size:raise ValueError('Existing V4 candidate file differs; not overwritten')
            tifs.append(output)
    if len(tifs)!=1:raise ValueError('Expected one representative V4 raster')
    proof.update(status='SAMPLE_VERIFIED',archive_integrity='PASS',archive_members=len(members));save_json(path.with_suffix('.zip.verified.json'),proof);ledger(proof)
    target=tifs[0];info=raster_info(target)
    native={'dataset':'D5_candidate_v4','product_version':'CAFA V4.0','figshare_record_version':5,'year':2019,'path':str(target),'actual_bytes':target.stat().st_size,'sha256':hash_file(target),'status':'SAMPLE_VERIFIED','raster':info,'source_archive':str(path),'archive_sha256':proof['sha256'],'scientific_analysis_authorized':False,'license_status':'NOT_SPECIFIED' if not source.get('license',{}).get('name') else source['license']['name']}
    save_json(target.with_suffix(target.suffix+'.verified.json'),native);ledger(native)
    old=RAW/'forest_age/CAFA_2019.tif';samples=[]
    with rasterio.open(old) as before,rasterio.open(target) as after:
        same_grid=before.crs==after.crs and before.shape==after.shape and np.allclose(list(before.transform),list(after.transform),rtol=0,atol=1e-7)
        if same_grid:
            for row in np.linspace(64,before.height-128,20,dtype=int):
                for col in np.linspace(64,before.width-128,20,dtype=int):
                    window=Window(int(col),int(row),64,64);a=before.read(1,window=window,masked=True);b=after.read(1,window=window,masked=True);valid=~np.ma.getmaskarray(a)&~np.ma.getmaskarray(b)
                    known=valid&(a.data>=0)&(b.data>=0);delta=b.data[known].astype(float)-a.data[known].astype(float)
                    samples.append({'row':int(row),'column':int(col),'pixels':a.size,'both_nonfill':int(valid.sum()),'both_forest_age_nonnegative':int(known.sum()),'changed_age_values':int((delta!=0).sum()),'mean_age_difference_years':float(delta.mean()) if len(delta) else None,'minimum_difference_years':float(delta.min()) if len(delta) else None,'maximum_difference_years':float(delta.max()) if len(delta) else None})
    pd.DataFrame(samples).to_csv(REPORT/'D5_v2_v4_2019_sample_comparison.csv',index=False)
    result={'candidate_status':'CANDIDATE_REPLACEMENT_VERIFIED' if same_grid else 'SEMANTIC_VALIDATION_PENDING','representative_download_verified':True,'same_native_grid_as_v2':same_grid,'sample_windows':len(samples),'comparison_scope':'systematic native 64x64 windows; not a full national difference census or ecological analysis','v4_native_metadata':info,'v2_retained':True,'active_version_changed':False,'license_status':native['license_status'],'temporal_leakage_risk':'Retrospective estimates: author documents bidirectional monitoring, ages before first disturbance, and full Landsat history through 2025; historical values are not guaranteed to use only contemporaneous inputs.','method_change':'V4 improved disturbance detection using optimal topographic correction; cited 2026 method is under review in provider metadata.','annual_download_condition':'Do not acquire all V4 years until formal version-switch decision; verify public annual accessibility separately.'}
    save_json(REPORT/'D5_v4_feasibility.json',result);status('D5_candidate_v4',result['candidate_status'],representative_year=2019,license_status=native['license_status'],active_D5_version='V2.0');log('CAFA_V4_CANDIDATE_CHECKED',same_grid=same_grid,sample_windows=len(samples),active_version_changed=False)

if __name__=='__main__':run()
