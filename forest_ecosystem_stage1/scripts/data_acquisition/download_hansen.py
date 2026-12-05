"""Official published tile template, China envelope manifest, pilot tile pair."""
import math,re,json,csv,base64
from common import *
from verify_downloads import raster_info

def run():
    html=(META/'D9_download_page.html').read_text(encoding='utf-8')
    match=re.search(r"var\s+BASE\w*\s*=\s*['\"]([^'\"]+)['\"]",html)
    # Infer only from a URL that is actually present in the official page.
    example=re.search(r'https://storage\.googleapis\.com/earthenginepartners-hansen/GFC-2025-v1\.13/Hansen_GFC-2025-v1\.13_lossyear_40N_080W\.tif',html)
    if not example:raise ValueError('Official tile URL example missing')
    prefix=example.group().split('lossyear_')[0];w,s,e,n=CFG['discovery_bbox'];rows=[]
    old_manifest=META/'D9_tiles.json'
    cached={x['filename']:x for x in json.loads(old_manifest.read_text(encoding='utf-8'))} if old_manifest.exists() else {}
    for north in range(math.ceil(s/10)*10,math.ceil(n/10)*10+1,10):
        for west in range(math.floor(w/10)*10,math.ceil(e/10)*10,10):
            for band in ['lossyear','datamask']:
                name=f'Hansen_GFC-2025-v1.13_{band}_{north:02d}N_{west:03d}E.tif';url=prefix+f'{band}_{north:02d}N_{west:03d}E.tif'
                previous=cached.get(name)
                if previous and previous.get('url')==url and previous.get('http_status')==200 and previous.get('expected_bytes') and previous.get('checksum'):
                    rows.append(previous);continue
                response=request('HEAD',url,allow_redirects=True)
                rows.append({'dataset':'D9','filename':name,'url':url,'path':str(RAW/REGISTRY['D9']['output']/name),'expected_bytes':int(response.headers['Content-Length']) if response.status_code==200 and 'Content-Length' in response.headers else None,'http_status':response.status_code,'band':band,'north':north,'west':west,'status':'MANIFEST_READY' if response.status_code==200 else 'SOURCE_UNAVAILABLE','selection':'China discovery envelope candidate; exact forest footprint filter pending'})
                md5_match=re.search(r'(?:^|,\s*)md5=([^,]+)',response.headers.get('x-goog-hash',''))
                if md5_match:rows[-1]['checksum']='md5:'+base64.b64decode(md5_match.group(1)).hex()
    save_json(META/'D9_tiles.json',rows)
    with (META/'D9_tile_manifest.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)));writer.writeheader();writer.writerows(rows)
    for item in rows:
        if item['north']!=30 or item['west']!=110 or item['http_status']!=200:continue
        proof=download(item);proof.update(status='SAMPLE_VERIFIED',raster=raster_info(item['path']),raw_lossyear_preserved=True);save_json(Path(item['path']).with_suffix('.tif.verified.json'),proof);ledger(proof)
    status('D9','SAMPLE_VERIFIED',verified_files=2,scope='One native 10-degree pilot tile pair; values 0-25 retained, post-2020 loss not removed at acquisition',envelope_available_bytes=sum(x['expected_bytes'] or 0 for x in rows),candidate_files=len(rows),missing_candidate_files=sum(x['http_status']!=200 for x in rows))

if __name__=='__main__':run()
