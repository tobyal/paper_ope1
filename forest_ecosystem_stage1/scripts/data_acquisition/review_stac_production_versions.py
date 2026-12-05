"""Explicit within-collection production selection; preserve the raw discovery.

Select the most recent production timestamp, not the largest/smoothest value.
Preparation does not change active catalogues. Activation requires the affected
region/year worker lock, so no running reader/writer can use mixed catalogues.
"""
import argparse,json,collections,datetime as dt,shutil
import numpy as np,rasterio
from common import *
from stream_stac import read_item,get_window,window_key
from verify_downloads import raster_info
from native_quality_control import gpp

POLICY='latest production UTC within identical Terra product, acquisition date, tile and Collection 061; never outcome-based'
SOURCE='https://landweb.modaps.eosdis.nasa.gov/help/hdf_filename'

def production(item):
    stamp=dt.datetime.strptime(item['id'].rsplit('.',1)[1],'%Y%j%H%M%S')
    delta=(dt.datetime.fromisoformat(item['properties']['created'].replace('Z','+00:00')).replace(tzinfo=None)-stamp).total_seconds()
    # One actual non-intersecting catalogue tile has created one second later.
    # Filename is the documented production identity; retain both timestamps.
    if abs(delta)>1:raise ValueError('Production timestamp and STAC created disagree by more than observed one-second precision')
    return stamp

def prepare():
    decisions=[];examples=[]
    for region in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions']:
        rid=region['region_id'];path=META/'stac_continuous/D4'/rid/'2014.json';obj=json.loads(path.read_text(encoding='utf-8'))
        if obj.get('production_selection_policy'):continue
        groups=collections.defaultdict(list)
        for item in obj['features']:groups[tuple(item['id'].split('.')[:-1])].append(item)
        chosen=[]
        for key,items in sorted(groups.items()):
            items.sort(key=production);latest=items[-1];chosen.append(latest)
            if len(items)==1:continue
            for item in items:
                assert item['collection']=='modis-17A2HGF-061' and item['properties']['platform']=='terra'
                for prop in ['proj:shape','proj:transform','proj:wkt2','start_datetime','end_datetime']:
                    assert item['properties'][prop]==latest['properties'][prop]
            decision=dict(region=rid,acquisition=latest['properties']['start_datetime'][:10],tile=latest['id'].split('.')[2],candidate_ids=[x['id'] for x in items],candidate_created=[x['properties']['created'] for x in items],filename_production_utc=[production(x).isoformat() for x in items],selected_item=latest['id'],policy=POLICY,source=SOURCE,filename_is_production_identity=True,created_precision_tolerance_seconds=1)
            decisions.append(decision)
            try:get_window(latest,region['bbox'])
            except ValueError:continue
            if decision['acquisition'] not in ['2014-01-01','2014-07-12']:continue
            arrays=[];records=[]
            for item in [items[0],latest]:
                win=get_window(item,region['bbox']);raw,provenance,af,crs=read_item('D4',item,window=win)
                for asset,a in raw.items():
                    p=next(x for x in provenance if x['source_asset']==asset);dest=RAW/'representative_samples'/window_key('D4',item,asset,win)/(asset+'.tif')
                    proof=verified(dest)
                    if not proof:
                        ensure_space(dest,a.nbytes);part=dest.with_suffix('.tif.part')
                        with rasterio.open(part,'w',driver='GTiff',width=a.shape[1],height=a.shape[0],count=1,dtype=a.dtype,crs=crs,transform=af,nodata=p['raw_nodata'],compress='deflate') as out:out.write(a,1);out.scales=(p['source_scale_metadata'],)
                        with rasterio.open(part) as check:assert np.array_equal(a,check.read(1))
                        os.replace(part,dest);proof=p|dict(path=str(dest),dataset='D4',status='SAMPLE_VERIFIED',actual_bytes=dest.stat().st_size,sha256=hash_file(dest),raster=raster_info(dest),retention='LEVEL_1_PRODUCTION_VERSION_ANOMALY',region=rid,no_resampling=True)
                        save_json(dest.with_suffix('.tif.verified.json'),proof);ledger(proof)
                values,valid,qc=gpp(raw);arrays.append((raw,values,valid));records.append(dict(item=item['id'],qa=qc,assets=provenance))
            examples.append(dict(region=rid,date=decision['acquisition'],oldest=items[0]['id'],selected=latest['id'],changed_raw_gpp_pixels=int((arrays[0][0]['Gpp_500m']!=arrays[1][0]['Gpp_500m']).sum()),changed_raw_qc_pixels=int((arrays[0][0]['Psn_QC_500m']!=arrays[1][0]['Psn_QC_500m']).sum()),changed_valid_mask_pixels=int((arrays[0][2]!=arrays[1][2]).sum()),records=records))
        reviewed=META/'reviewed_catalog/D4'/rid/'2014.json'
        save_json(reviewed,obj|dict(features=chosen,production_selection_policy=POLICY,original_catalog_sha256=hash_file(path),original_catalog_path=str(path),selection_rule_source=SOURCE))
        log('GPP_PRODUCTION_REVIEW_PREPARED',region=rid,original_items=len(obj['features']),selected_items=len(chosen))
    save_json(REPORT/'gpp_production_version_review.json',dict(policy=POLICY,source=SOURCE,decisions=decisions,real_native_comparisons=examples,numerical_outcomes_not_used_for_selection=True,collection_changed=False,active_catalogue_changed=False))

def activate():
    for region in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions']:
        rid=region['region_id']
        with process_lock(META/f'.modis-partition-{rid}-2014.lock',timeout=1):
            path=META/'stac_continuous/D4'/rid/'2014.json';reviewed=META/'reviewed_catalog/D4'/rid/'2014.json';obj=json.loads(reviewed.read_text(encoding='utf-8'));current=json.loads(path.read_text(encoding='utf-8'))
            if current.get('production_selection_policy')==POLICY:continue
            assert hash_file(path)==obj['original_catalog_sha256']
            old=META/'stac_catalog_history/D4'/rid/'2014_all_production_versions.json';old.parent.mkdir(parents=True,exist_ok=True)
            if not old.exists():shutil.copy2(path,old)
            assert hash_file(old)==obj['original_catalog_sha256'];save_json(path,obj)
    report=json.loads((REPORT/'gpp_production_version_review.json').read_text(encoding='utf-8'));report.update(active_catalogue_changed=True,activated_utc=now());save_json(REPORT/'gpp_production_version_review.json',report)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--activate',action='store_true');a=parser.parse_args();activate() if a.activate else prepare()
