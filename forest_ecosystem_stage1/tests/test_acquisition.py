"""Infrastructure fixtures only; no simulated data are used as research observations."""
import sys,json,hashlib,threading
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
import numpy as np,pytest,requests,rasterio,yaml
from affine import Affine

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
import common
from download_stac import window_for_bbox,ASSETS

@pytest.fixture
def local_download(tmp_path,monkeypatch):
    for key in ['META','LOG']:
        p=tmp_path/key;p.mkdir();monkeypatch.setattr(common,key,p)
    monkeypatch.setitem(common.CFG,'minimum_free_gib',0)
    data=b'isolated-http-protocol-test-fixture'*1000
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            begin=int(self.headers.get('Range','bytes=0-').split('=')[1].split('-')[0]);calls.append(begin)
            self.send_response(206 if 'Range' in self.headers else 200);self.send_header('Content-Length',str(len(data)-begin));self.send_header('ETag','"fixture-v1"')
            if 'Range' in self.headers:self.send_header('Content-Range',f'bytes {begin}-{len(data)-1}/{len(data)}')
            self.end_headers();self.wfile.write(data[begin:])
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    monkeypatch.setattr(common,'request',lambda method,url,**kwargs:requests.request(method,url,timeout=5,**kwargs))
    item={'dataset':'UNIT_TEST_ONLY','url':f'http://127.0.0.1:{server.server_port}/fixture','path':str(tmp_path/'fixture.bin'),'expected_bytes':len(data),'checksum':'md5:'+hashlib.md5(data).hexdigest()}
    yield item,data,calls
    server.shutdown();server.server_close()

def test_resume_from_saved_bytes_and_skip_verified(local_download):
    item,data,calls=local_download;p=Path(item['path']);p.with_suffix('.bin.part').write_bytes(data[:1234]);proof=common.download(item)
    assert calls==[1234] and p.read_bytes()==data and proof['checksum_verified']
    common.download(item)
    assert calls==[1234]

def test_checksum_failure_never_publishes_final(local_download):
    item,data,calls=local_download;item['checksum']='md5:'+'0'*32
    with pytest.raises(ValueError,match='checksum'):common.download(item)
    assert not Path(item['path']).exists() and Path(item['path']).with_suffix('.bin.part').exists()

def test_preserve_unverified_existing_destination(local_download):
    item,data,calls=local_download;Path(item['path']).write_bytes(b'existing-user-file')
    with pytest.raises(ValueError,match='Unverified destination'):common.download(item)
    assert Path(item['path']).read_bytes()==b'existing-user-file' and calls==[]

def test_cached_file_must_match_current_publisher_manifest(local_download):
    item,data,calls=local_download;common.download(item)
    changed={**item,'checksum':'md5:'+'0'*32}
    with pytest.raises(ValueError,match='publisher checksum'):common.download(changed)
    assert Path(item['path']).read_bytes()==data and len(calls)==1

def test_sanitize_signed_urls_and_integer_category_keys():
    value=common.sanitize({10:None,'href':'https://example.test/a.tif?sig=secret&token=secret','access_token':'secret'})
    assert value=={'10':None,'href':'https://example.test/a.tif'}

def test_native_window_has_no_fractional_pixel_shift():
    affine=Affine(.1,0,100,0,-.1,40)
    win=window_for_bbox(affine,'EPSG:4326',[100.12,39.62,100.38,39.88],100,100)
    assert tuple(win.flatten())==(1,1,3,3)

def test_exact_required_modis_assets_only():
    assert len(ASSETS['D3'])==6 and set(ASSETS['D4'])=={'Gpp_500m','Psn_QC_500m'}
    assert not {'PsnNet_500m','sur_refl_b04','sur_refl_b05'} & set(sum(ASSETS.values(),[]))

def test_real_legacy_d1_mapping_stays_unassigned():
    obj=yaml.safe_load((common.META/'D1_legacy_class_mapping.yaml').read_text(encoding='utf-8'))
    assert obj['class_mapping_verified'] is False and set(obj['class_mapping'].values())=={None}

def test_real_gpp_four_historical_years_and_raw_qc():
    proofs=[json.loads(p.read_text(encoding='utf-8')) for p in (common.RAW/'modis_gpp').glob('*/*.verified.json')]
    assert len(proofs)==8
    years={int(p['source_item'].split('.A')[1][:4]) for p in proofs}
    assert years=={2003,2010,2018,2020}
    for p in proofs:
        with rasterio.open(common.resolve_historical_path(p['path'])) as ds:
            assert ds.count==1 and ds.width<2400 and ds.height<2400
            if p['source_asset']=='Psn_QC_500m':assert ds.dtypes[0]=='uint8'
        assert common.hash_file(p['path'])==p['sha256'] and p['quality_bits_preserved']

def test_real_gee_native_values_match_cloud():
    p=json.loads((common.REPORT/'gee_native_value_crosscheck.json').read_text(encoding='utf-8'))
    assert p['n_values']==29 and all(x['matches_float32'] for x in p['checks'])

def test_real_gee_fill_metadata_and_native_arrays_are_explicit():
    for name,fill in [('era5_land',-9999),('modis_landcover',65535)]:
        for path in (common.RAW/name).glob('*.verified.json'):
            proof=json.loads(path.read_text(encoding='utf-8'))
            with rasterio.open(common.resolve_historical_path(proof['path'])) as ds:assert ds.nodata==fill
            assert proof['export_fill_value']==fill and common.hash_file(proof['path'])==proof['sha256']

def test_real_cafa_uses_requested_historical_product():
    p=json.loads((common.RAW/'forest_age/CAFA_2019.tif.verified.json').read_text(encoding='utf-8'))
    assert p['scientific_product_version']=='CAFA V2.0' and p['figshare_record_version']==3
    assert p['raster']['resolution']==[30.,30.] and p['raster']['nodata']==[32767.]
