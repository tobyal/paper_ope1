"""Anonymous S3 tile inventory, regional envelope only, one in-China pilot tile."""
import xml.etree.ElementTree as ET
import argparse,re,csv,math
from common import *
from verify_downloads import raster_info

def manifest():
    spec=REGISTRY['D7'];ns={'s':'http://s3.amazonaws.com/doc/2006-03-01/'};w,s,e,n=CFG['discovery_bbox'];rows=[]
    for lat in range(math.floor(s),math.ceil(n)):
        token=None
        while True:
            params={'list-type':'2','prefix':spec['prefix']+f'SRTM_GL1_srtm/N{lat:02d}E','max-keys':1000}
            if token:params['continuation-token']=token
            response=request('GET',spec['source'],params=params);response.raise_for_status();root=ET.fromstring(response.text)
            for x in root.findall('s:Contents',ns):
                key=x.findtext('s:Key',namespaces=ns);match=re.search(r'N(\d+)E(\d+)\.tif$',key or '')
                if not match:continue
                ilat,ilon=map(int,match.groups())
                if ilon+1<=w or ilon>=e:continue
                rows.append({'dataset':'D7','filename':Path(key).name,'url':spec['source']+'/'+key,'expected_bytes':int(x.findtext('s:Size',namespaces=ns)),'path':str(RAW/spec['output']/Path(key).name),'south':ilat,'west':ilon,'selection':'China discovery envelope candidate; national forest-footprint filter pending','status':'MANIFEST_READY'})
            token=root.findtext('s:NextContinuationToken',namespaces=ns)
            if not token:break
    save_json(META/'D7_tiles.json',rows)
    with (META/'D7_tile_manifest.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    return rows

def run():
    rows=manifest();pilot=next(x for x in rows if x['filename']=='N28E118.tif');proof=download(pilot);proof.update(status='SAMPLE_VERIFIED',raster=raster_info(pilot['path']));save_json(Path(pilot['path']).with_suffix('.tif.verified.json'),proof);ledger(proof)
    status('D7','SAMPLE_VERIFIED',verified_files=1,envelope_candidate_tiles=len(rows),envelope_candidate_bytes=sum(x['expected_bytes'] for x in rows),scope='One native SRTM tile within China; candidates include neighboring-country parts and are not approved full downloads')

if __name__=='__main__':run()
