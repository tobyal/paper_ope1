"""Discover all pilot source calendars; national rows are planning only, not jobs."""
import json,datetime as dt
import numpy as np,pandas as pd
from pyproj import Transformer
from common import *
import stream_stac
from stream_stac import get_window
from native_quality_control import period
from forest_spatial_index import GRID_VERSION,map_year

def run():
    CFG['read_timeout_seconds']=30
    regions=json.loads((META/'pilot_regions.json').read_text())['regions'];rows=[];errors=[]
    planning=META/'planning_catalog';planning.mkdir(exist_ok=True)
    # Independent catalogue location avoids competing with active acquisition
    # writers. Existing actual catalogue files are reused read-only.
    original_meta=stream_stac.META;stream_stac.META=planning
    for dataset in ['D3','D4','D8']:
        for region in regions:
            for year in range(2003 if dataset!='D8' else 2000,2021):
                log('SOURCE_CALENDAR_QUERY_START',dataset=dataset,region=region['region_id'],year=year)
                actual=original_meta/'stac_continuous'/dataset/region['region_id']/f'{year}.json'
                try:
                    items=json.loads(actual.read_text())['features'] if actual.exists() else stream_stac.discover_year(dataset,region,year)
                    for item in items:
                        date=item['properties']['start_datetime'][:10]
                        if date[:4]!=str(year) or dataset=='D8' and date<'2000-11-01':continue
                        try:win=get_window(item,region['bbox'])
                        except ValueError:continue
                        start,end,days=period(item) if dataset!='D8' else (date,item['properties']['end_datetime'][:10],None)
                        rows.append(dict(dataset=dataset,region_id=region['region_id'],date=date,period_end=str(end),period_days=days,product=REGISTRY[dataset]['collection'],source_item=item['id'],required_assets=stream_stac.ASSETS[dataset],source_tile=[item['properties']['modis:horizontal-tile'],item['properties']['modis:vertical-tile']],native_window=list(win.flatten()),native_affine=item['properties']['proj:transform'],grid_ids=region['grid_ids'],grid_version=GRID_VERSION,forest_map_year=map_year(year),source_discovered=True,source_file_checksums='not supplied',status='SOURCE_ITEM_VERIFIED_PROCESSING_STATE_IN_SEPARATE_MANIFEST'))
                except Exception as error:
                    errors.append(dict(dataset=dataset,region=region['region_id'],year=year,error=safe_error(error)))
                    log('SOURCE_CALENDAR_QUERY_FAILED',dataset=dataset,region=region['region_id'],year=year,error=safe_error(error))
            log('PILOT_SOURCE_CALENDAR_DISCOVERED',dataset=dataset,region=region['region_id'],rows_so_far=len(rows))
    for region in regions:
        for year in range(1981,2021):
            dates=pd.date_range(f'{year}-01-01',f'{year}-12-31').strftime('%Y-%m-%d').tolist()
            for offset in range(0,len(dates),128):rows.append(dict(dataset='D2',region_id=region['region_id'],year=year,expected_dates=dates[offset:offset+128],required_variables=REGISTRY['D2']['bands'],grid_ids=region['grid_ids'],grid_version=GRID_VERSION,product=REGISTRY['D2']['collection'],status='CALENDAR_EXPECTED_ACTUAL_SOURCE_CHECK_PER_EXTRACTION_CHUNK'))
    path=META/'continuous_pilot_manifest.jsonl';path.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows),encoding='utf-8');save_json(REPORT/'continuous_manifest_discovery.json',dict(rows=len(rows),errors=errors,sha256=hash_file(path)))
    candidate=pd.read_parquet(META/'forest_candidate_grid.parquet');tr=Transformer.from_crs('EPSG:4326','+proj=sinu +a=6371007.181 +b=6371007.181 +lon_0=0 +units=m',always_xy=True);tiles=set();srtm=set();hansen=set()
    for dx,dy in [(-.05,-.05),(-.05,.05),(.05,-.05),(.05,.05)]:
        lon=candidate.longitude.to_numpy()+dx;lat=candidate.latitude.to_numpy()+dy;x,y=tr.transform(lon,lat);h=np.floor((x+20015109.354)/1111950.5196667).astype(int);v=np.floor((10007554.677-y)/1111950.5196667).astype(int);tiles.update(zip(h.tolist(),v.tolist()));srtm.update(zip(np.floor(lat).astype(int).tolist(),np.floor(lon).astype(int).tolist()));hansen.update(zip((np.ceil(lat/10)*10).astype(int).tolist(),(np.floor(lon/10)*10).astype(int).tolist()))
    national=[]
    for ds in ['D3','D4','D8']:
        for h,v in sorted(tiles):national.append(dict(dataset=ds,h=h,v=v,selection='CVP historical-union candidate ERA5 cell geographic footprint',status='SPATIAL_CANDIDATE_ONLY_NO_NATIONAL_SOURCE_DOWNLOAD',years=[2003 if ds!='D8' else 2000,2020]))
    for lat,lon in sorted(srtm):national.append(dict(dataset='D7',south=lat,west=lon,status='SPATIAL_CANDIDATE_ONLY'))
    for lat,lon in sorted(hansen):national.append(dict(dataset='D9',north=lat,west=lon,assets=['lossyear','datamask'],status='SPATIAL_CANDIDATE_ONLY'))
    national.append(dict(dataset='D2',candidate_grid_count=len(candidate),expected_daily_steps=14610,variables=REGISTRY['D2']['bands'],status='SPATIAL_CANDIDATE_ONLY'))
    (META/'national_candidate_manifest.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in national),encoding='utf-8');save_json(REPORT/'national_forest_tile_plan.json',dict(candidate_cells=len(candidate),modis_tiles=len(tiles),srtm_tiles=len(srtm),hansen_tile_pairs=len(hansen),national_raw_download_started=False,not_a_national_coverage_claim=True))

if __name__=='__main__':run()
