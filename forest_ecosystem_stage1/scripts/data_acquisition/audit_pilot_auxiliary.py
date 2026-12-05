"""Exact auxiliary calendars and area invariants, separate from core calendars."""
import json
import numpy as np,pandas as pd
from common import *
from forest_spatial_index import OUT

def run():
    rows=[];errors=[];stats=[]
    regions=json.loads((META/'pilot_regions.json').read_text())['regions']
    for dataset,folder,expected in [('D6','forest_attributes',{f'{y}-01-01' for y in range(2003,2021)}),('D8','disturbances',set(pd.date_range('2000-11-01','2020-12-01',freq='MS').strftime('%Y-%m-%d')))]:
        for region in regions:
            paths=list((OUT/folder).glob(f'year=*/{region["region_id"]}.parquet'));f=pd.concat([pd.read_parquet(p) for p in paths],ignore_index=True) if paths else pd.DataFrame()
            if len(f):
                if f.duplicated(['grid_id','date','forest_type']).any():errors.append(f'{dataset}/{region["region_id"]}: duplicate key')
                valid='classified_valid_area_m2' if dataset=='D6' else 'valid_observed_area_m2'
                if ((f[valid]<-1e-6)|(f[valid]>f.target_area_m2+1e-4)).any():errors.append(f'{dataset}/{region["region_id"]}: invalid supported area')
                if dataset=='D6':
                    sums=f[[f'lc_{c}_area_m2' for c in range(1,18)]].sum(axis=1)
                    if not np.allclose(sums,f[valid],rtol=1e-9,atol=1e-4):errors.append('D6 class areas do not sum to valid area')
                else:
                    if ((f.burned_forest_area_m2<0)|(f.burned_forest_area_m2>f[valid]+1e-4)).any():errors.append('D8 burned area out of range')
                    if f.loc[f[valid]==0,'burned_forest_area_m2'].notna().any():errors.append('D8 missing area incorrectly assigned burned area')
                for kind,g in f.groupby('forest_type'):
                    target=g.target_area_m2.sum();stats.append(dict(dataset=dataset,region=region['region_id'],forest_type=kind,rows=len(g),valid_area_fraction=g[valid].sum()/target if target else None))
            for gid in region['grid_ids']:
                for kind in ['natural','planted']:
                    sub=f[(f.grid_id==gid)&(f.forest_type==kind)] if len(f) else f;found=set(sub.date) if len(sub) else set()
                    rows.append(dict(dataset=dataset,region=region['region_id'],grid_id=gid,forest_type=kind,expected_time_steps=len(expected),processed_time_steps=len(found&expected),missing_time_steps=len(expected-found),unexpected_time_steps=len(found-expected),complete=found==expected))
    coverage=pd.DataFrame(rows);coverage.to_csv(REPORT/'auxiliary_continuous_coverage.csv',index=False);pd.DataFrame(stats).to_csv(REPORT/'auxiliary_quality_statistics.csv',index=False)
    static=json.loads((META/'stage1b_static_pilot_manifest.json').read_text());static_ok=True
    for row in static:
        p=Path(row['path']);proof=verified(p)
        if not proof:errors.append('Static file verification failed: '+str(p));static_ok=False
    sif=pd.read_csv(REPORT/'D10_pilot_native_coverage.csv');sif_ok=True
    for row in sif.to_dict('records'):
        if hash_file(row['path'])!=row['output_sha256']:errors.append('SIF structured hash failed');sif_ok=False
        f=pd.read_parquet(row['path']);expected=31 if row['year']==2018 else 46
        if row['native_time_steps']!=expected or f.date.nunique()!=expected:errors.append('SIF native coverage mismatch');sif_ok=False
    complete=bool(coverage.complete.all()) and static_ok and sif_ok and not errors
    result=dict(utc=now(),complete=complete,area_and_key_invariants_pass=not errors,errors=errors,D6_D8_calendars_complete=bool(coverage.complete.all()),static_files=len(static),static_verified=static_ok,D10_partitions=len(sif),D10_native_coverage_verified=sif_ok,D10_2018_Jan_Apr='source unavailable; not filled',D10_interpretation='native 0.05 degree values; no forest-specific inference',D6_QA='accept classified official labels including source backfilling/relabeling; exclude QC 1 and 3 unclassified; raw QC histogram retained')
    save_json(REPORT/'auxiliary_validation.json',result);print(json.dumps(result))
    return result

if __name__=='__main__':run()
