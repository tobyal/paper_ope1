"""Validate identities and complete calendars, never file counts alone."""
import datetime as dt,json
from pathlib import Path
import numpy as np,pandas as pd
from common import META,REPORT,hash_file
from forest_spatial_index import OUT

def expected_dates(dataset):
    if dataset=='D2':return set(pd.date_range('1981-01-01','2020-12-31').strftime('%Y-%m-%d'))
    return {(dt.date(y,1,1)+dt.timedelta(days=n)).isoformat() for y in range(2003,2021) for n in range(0,(dt.date(y+1,1,1)-dt.date(y,1,1)).days,8)}

def check_calendar(frame,dataset,grid_ids):
    expected=expected_dates(dataset);keys=['grid_id','date']+(['forest_type'] if dataset!='D2' else [])
    duplicate=frame.duplicated(keys).any() if len(frame) else False
    rows=[]
    for gid in grid_ids:
        for kind in ([None] if dataset=='D2' else ['natural','planted']):
            sub=frame[frame.grid_id==gid] if len(frame) else frame
            if kind and len(sub):sub=sub[sub.forest_type==kind]
            found=set(sub.date) if len(sub) else set()
            if dataset=='D2':
                from common import REGISTRY
                valid=int(sub[REGISTRY['D2']['bands']].notna().all(axis=1).sum()) if len(sub) else 0;sufficient=valid
            else:
                prefix='evi' if dataset=='D3' else 'gpp';valid=int((sub[prefix+'_valid_area_m2']>0).sum()) if len(sub) else 0;sufficient=int(sub.sufficient_valid_forest_area.sum()) if len(sub) else 0
            rows.append(dict(dataset=dataset,grid_id=gid,forest_type=kind,expected_time_steps=len(expected),successfully_aggregated_time_steps=len(found&expected),valid_observation_time_steps=valid,sufficient_area_time_steps=sufficient,missing_processing_time_steps=len(expected-found),unexpected_time_steps=len(found-expected),duplicate_keys=bool(duplicate),complete=found==expected and not duplicate))
            if dataset!='D2':
                rows[-1]['positive_target_area_time_steps']=int((sub[prefix+'_target_area_m2']>0).sum()) if len(sub) else 0
                rows[-1]['zero_target_area_time_steps']=int((sub[prefix+'_target_area_m2']==0).sum()) if len(sub) else 0
    return pd.DataFrame(rows)

def audit():
    regions=json.loads((META/'pilot_regions.json').read_text())['regions'];outputs=[];missing=[]
    for dataset,folder in [('D2','era5_daily'),('D3','evi_8day'),('D4','gpp_8day')]:
        for region in regions:
            paths=list((OUT/folder).glob(f'year=*/{region["region_id"]}.parquet'));frame=pd.concat([pd.read_parquet(p) for p in paths],ignore_index=True) if paths else pd.DataFrame()
            table=check_calendar(frame,dataset,region['grid_ids']);table['region']=region['region_id']
            sources=set()
            if dataset!='D2':
                for root in [META,META/'planning_catalog']:
                    for p in (root/'stac_continuous'/dataset/region['region_id']).glob('*.json'):
                        obj=json.loads(p.read_text());sources.update(x['properties']['start_datetime'][:10] for x in obj['features'])
            else:
                sources=set(frame.date) if len(frame) else set()
            table['source_discovered_time_steps']=len(sources&expected_dates(dataset));table['successfully_read_time_steps']=table.successfully_aggregated_time_steps
            outputs.append(table)
            actual=set(frame.date) if len(frame) else set()
            for date in sorted(expected_dates(dataset)-actual):missing.append(dict(dataset=dataset,region=region['region_id'],date=date,status='SOURCE_DISCOVERED_PROCESSING_PENDING_OR_FAILED' if date in sources else 'SOURCE_NOT_YET_DISCOVERED',grid_count=region['grid_count']))
    result=pd.concat(outputs,ignore_index=True);result.to_csv(REPORT/'continuous_research_data_coverage.csv',index=False);result.to_csv(META/'coverage_report.csv',index=False);result.to_csv(REPORT/'continuous_pilot_coverage.csv',index=False)
    pd.DataFrame(missing,columns=['dataset','region','date','status','grid_count']).to_csv(REPORT/'continuous_pilot_missing_items.csv',index=False)
    return result

def validate_manifest(path,verify_hashes=True):
    errors=[];count=0
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        rec=json.loads(line)
        if rec.get('state')!='VERIFIED':continue
        p=Path(rec['output_path'])
        if not p.exists() or (verify_hashes and hash_file(p)!=rec['output_sha256']):errors.append(rec['processing_id'])
        count+=1
    coverage_path=REPORT/'continuous_research_data_coverage.csv'
    continuous=bool(pd.read_csv(coverage_path).complete.all()) if coverage_path.exists() else False
    return dict(verified_records=count,hash_errors=errors,hashes_recomputed=verify_hashes,integrity_pass=not errors and count>0,continuous_coverage_complete=continuous,counts_are_not_completeness_criteria=True)

if __name__=='__main__':audit()
