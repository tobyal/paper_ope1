"""Pin CAFA product V2.0 to Figshare record version 3; do not replace with current V4."""
import json
from common import *
from verify_downloads import raster_info

def run():
    obj=json.loads((META/'D5_version_3.json').read_text(encoding='utf-8'))
    if 'Version 2.0' not in obj['description']:raise ValueError('Requested CAFA scientific product version not verified')
    f=next(x for x in obj['files'] if x['name']=='CAFA_2019.tif')
    item={'dataset':'D5','filename':f['name'],'year':2019,'path':str(RAW/REGISTRY['D5']['output']/f['name']),'url':f['download_url'],'expected_bytes':f['size'],'checksum':'md5:'+f['computed_md5'],'scientific_product_version':'CAFA V2.0','figshare_record_version':3,'status':'MANIFEST_READY'}
    save_json(META/'D5_selected_files.json',[item]);ledger(item)
    if f['size']>CFG['pilot_storage_budget_gib']*1024**3:raise OSError('Representative CAFA file exceeds configured storage budget')
    proof=download(item);proof.update(status='SAMPLE_VERIFIED',raster=raster_info(item['path']),category_definitions={'non_forest':-1,'disturbance_year_forest_age':0},definition_evidence='https://api.figshare.com/v2/articles/24464170/versions/3');save_json(Path(item['path']).with_suffix('.tif.verified.json'),proof);ledger(proof)
    status('D5','SAMPLE_VERIFIED',verified_years=[2019],missing_years=[y for y in range(2003,2021) if y!=2019],product_version='CAFA V2.0',figshare_record_version=3,annual_source='https://drive.google.com/drive/folders/1exF1KpGr0EJqZ10yqPIkzqLfh6gGj3Sa',note='Figshare contains only 2019; do not infer remaining years from a single static map')

if __name__=='__main__':run()
