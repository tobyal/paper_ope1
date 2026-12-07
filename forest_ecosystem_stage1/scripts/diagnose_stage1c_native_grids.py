"""Read actual source transforms; no resampling or scientific tolerance changes."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import ee,numpy as np
from affine import Affine
from common import ROOT,REPORT,save_json
from server_gee import initialize
from stage1c_native_support import build_plan
from stream_stac import discover_year

plan=build_plan();region={'region_id':'national_frozen_stage1c','bbox':plan['bbox']}
items=discover_year('D8',region,2000);b=plan['blocks'][0]
first=next(i for i in items if int(i['properties']['modis:horizontal-tile'])==b['h'] and int(i['properties']['modis:vertical-tile'])==b['v'])
af=Affine(*first['properties']['proj:transform'])*Affine.translation(*b['window'][:2])
results={'D8':{'item':first['id'],'source_transform':list(af)[:6],'reference':b['affine'],'difference':(np.array(list(af)[:6])-b['affine']).tolist()}}
initialize();record=json.loads((REPORT/'stage1c_gpp_source_investigation.json').read_text())['quality_records'][0]
image=ee.ImageCollection('MODIS/061/MOD17A2HGF').filterDate(record['date'],record['date'][:4]+'-01-02').first()
info=image.select('Gpp').projection().getInfo();native=Affine(*info['transform']);af=Affine(*record['assets'][0]['native_affine'])
results['D4']={'GEE':info,'PC_window':list(af)[:6],'PC_window_in_GEE_pixels':list((~native)*(af.c,af.f)),'resolution_difference':[native.a-af.a,native.e-af.e]}
save_json(REPORT/'stage1c_native_grid_diagnostic.json',results);print(json.dumps(results,indent=2))
