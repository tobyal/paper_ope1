"""Nationwide exact CVP/ERA5 overlap and lag-map stability, with block checkpoints.

Uses the validated Stage 1B geometry and native grids. No ecological observations
are read. Different CVP origins are matched geographically, never by array index.
"""
import argparse, concurrent.futures, datetime, hashlib, json, math, multiprocessing, os
from pathlib import Path
import numpy as np
import pandas as pd
import rasterio
import shapely
from pyproj import Transformer
from shapely.geometry import GeometryCollection
from shapely.ops import transform as transform_geometry
from common import ROOT, RAW, META, REPORT, hash_file, save_json, ensure_space, process_lock
from forest_spatial_index import ERA, YEARS, rectangle_poly, AREA_VERSION, GRID_VERSION

BASE=ROOT/'data/processed/final_research_dataset_v1'
CHECK=BASE/'quality_control/forest_domain'
FROZEN=META/'final_dataset_v1'
MAPS={}
TRANSFORMER=None

def initialize():
    global TRANSFORMER
    for year in YEARS:
        with rasterio.open(RAW/f'forest_type_cvp/{year}pnf.tif') as ds:
            a=ds.read(1)
            if not set(np.unique(a))<={-128,2,33}:raise ValueError('Unexpected CVP class')
            if year!=YEARS[0] and ds.crs!=MAPS[YEARS[0]][2]:raise ValueError('CVP CRS mismatch')
            MAPS[year]=(a,ds.transform,ds.crs)
    TRANSFORMER=Transformer.from_crs('EPSG:4326',MAPS[YEARS[0]][2],always_xy=True)

def class_polygons(poly,year):
    a,af,_=MAPS[year]
    left,bottom,right,top=poly.bounds
    c0,r0=(~af)*(left,top);c1,r1=(~af)*(right,bottom)
    c0=max(0,math.floor(c0));r0=max(0,math.floor(r0));c1=min(a.shape[1],math.ceil(c1));r1=min(a.shape[0],math.ceil(r1))
    result={}
    for code in [2,33]:
        if c1<=c0 or r1<=r0:result[code]=GeometryCollection();continue
        rr,cc=np.where(a[r0:r1,c0:c1]==code)
        if not len(rr):result[code]=GeometryCollection();continue
        x0,y0=af*(cc+c0,rr+r0);x1,y1=af*(cc+c0+1,rr+r0+1)
        pieces=shapely.box(x0,y1,x1,y0)
        # Union only same-class adjacent native cells; then clip the target cell.
        result[code]=shapely.intersection(shapely.union_all(pieces),poly)
    return result

def process_block(job):
    index,grids,signature=job
    path=BASE/'forest_grid_attributes'/f'block={index:04d}'/'part.parquet'
    geompath=BASE/'quality_control/forest_geometries'/f'block={index:04d}.parquet'
    proof=CHECK/f'{index:04d}.json'
    if proof.exists():
        old=json.loads(proof.read_text())
        if old['signature']==signature and path.exists() and geompath.exists() and hash_file(path)==old['sha256'] and hash_file(geompath)==old['geometry_sha256']:
            return index,old['rows'],'REUSED'
        raise ValueError('Existing forest domain partition has changed; explicit revision required')
    ensure_space(path,64*1024**2)
    records=[];geometries=[]
    for g in grids:
        poly=transform_geometry(TRANSFORMER.transform,rectangle_poly(ERA,g['grid_row'],g['grid_col']))
        total=poly.area;previous=None
        for yi,year in enumerate(YEARS):
            current=class_polygons(poly,year)
            areas={k:v.area for k,v in current.items()}
            forest=sum(areas.values())
            if forest>total+1e-3:raise ValueError('Forest exceeds grid area')
            row={k:v for k,v in g.items() if k!='scope'}
            row.update(forest_map_year=year,previous_forest_map_year=YEARS[yi-1] if yi else None,
                       total_grid_area=total,grid_area_m2=total,natural_mapped_area=areas[2],planted_mapped_area=areas[33],
                       total_mapped_forest_area=forest,unknown_or_nodata_area=max(0,total-forest),
                       mapped_forest_fraction=forest/total,natural_share_of_mapped_forest=areas[2]/forest if forest else np.nan,
                       planted_share_of_mapped_forest=areas[33]/forest if forest else np.nan,
                       area_method=AREA_VERSION,grid_version=GRID_VERSION,
                       forest_identity_uncertainty='five-year snapshots; unknown datum transformation; NoData not confirmed nonforest')
            for code,name in [(2,'natural'),(33,'planted')]:
                stable=shapely.intersection(current[code],previous[code]).area if previous is not None else np.nan
                row[name+'_same_type_overlap_area']=stable
                row[name+'_historical_stability_fraction']=stable/areas[code] if areas[code]>0 else np.nan
                row[name+'_target_fraction_of_grid']=areas[code]/total
                reasons=[]
                if forest/total<.30:reasons.append('mapped_forest_fraction_below_0.30')
                if areas[code]/total<.10:reasons.append('target_fraction_below_0.10')
                if areas[code]<5e6:reasons.append('target_area_below_5km2')
                row[name+'_eligible']=not reasons
                row[name+'_exclusion_reasons']=';'.join(reasons)
            records.append(row)
            geometries.append({'grid_id':g['grid_id'],'forest_map_year':year,
                               'natural_wkb':shapely.to_wkb(current[2]),'planted_wkb':shapely.to_wkb(current[33])})
            previous=current
    frame=pd.DataFrame(records);geometry=pd.DataFrame(geometries)
    path.parent.mkdir(parents=True,exist_ok=True);geompath.parent.mkdir(parents=True,exist_ok=True)
    for dest,table in [(path,frame),(geompath,geometry)]:
        tmp=dest.with_suffix('.parquet.part');table.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,dest)
    save_json(proof,{'signature':signature,'rows':len(frame),'sha256':hash_file(path),'geometry_sha256':hash_file(geompath),
                     'path':str(path.relative_to(ROOT)),'geometry_path':str(geompath.relative_to(ROOT))})
    return index,len(frame),'VERIFIED'

def finalize(signature):
    f=pd.concat([pd.read_parquet(p) for p in sorted((BASE/'forest_grid_attributes').glob('block=*/part.parquet'))],ignore_index=True)
    if len(f)!=63131*7 or f.duplicated(['grid_id','forest_map_year']).any():raise ValueError('Incomplete/duplicate domain calendar')
    old=pd.read_parquet(META/'forest_spatial_index.parquet')
    keys=['grid_id','forest_map_year'];paired=f.set_index(keys).loc[old.set_index(keys).index]
    deviations={}
    for col in ['total_grid_area','natural_mapped_area','planted_mapped_area','total_mapped_forest_area','unknown_or_nodata_area']:
        delta=np.abs(paired[col].to_numpy()-old[col].to_numpy())
        deviations[col]=float(delta.max())
        if delta.max()>.01:raise ValueError('Stage 1B exact area regression: '+col)
    stats=[]
    for threshold in [.20,.30,.50]:
        natural=(f.mapped_forest_fraction>=threshold)&(f.natural_target_fraction_of_grid>=.1)&(f.natural_mapped_area>=5e6)
        planted=(f.mapped_forest_fraction>=threshold)&(f.planted_target_fraction_of_grid>=.1)&(f.planted_mapped_area>=5e6)
        for y in [*YEARS,'historical_union']:
            mask=pd.Series(True,index=f.index) if y=='historical_union' else f.forest_map_year.eq(y)
            ns=set(f.loc[mask&natural,'grid_id']);ps=set(f.loc[mask&planted,'grid_id'])
            stats.append({'mapped_forest_threshold':threshold,'forest_map_year':y,'natural_grids':len(ns),'planted_grids':len(ps),
                          'mixed_grids':len(ns&ps),'union_grids':len(ns|ps),'target_type_fraction':.10,'target_type_minimum_km2':5})
    pd.DataFrame(stats).to_csv(REPORT/'national_forest_sample_statistics.csv',index=False)
    selected=f[f.natural_eligible|f.planted_eligible]
    registry=selected[['grid_id','grid_row','grid_col','longitude','latitude','total_grid_area']].drop_duplicates('grid_id').sort_values('grid_id')
    registry['spatial_block_id']=registry.grid_row.floordiv(10).astype(str)+'_'+registry.grid_col.floordiv(10).astype(str)
    FROZEN.mkdir(parents=True,exist_ok=True)
    registry.to_parquet(FROZEN/'spatial_grid_registry.parquet',index=False,compression='zstd')
    annual=[]
    for observation_year in range(1990,2021):
        before=[y for y in YEARS if y<observation_year]
        annual.append({'observation_year':observation_year,'forest_map_year':max(before) if before else None,
                       'forest_map_age_years':observation_year-max(before) if before else None,
                       'forest_identity_available':bool(before),'map_switch':observation_year in [1991,1996,2001,2006,2011,2016],
                       'reason':None if before else 'No strictly prior CVP map; 1990 identity unavailable'})
    pd.DataFrame(annual).to_csv(FROZEN/'historical_identity_calendar.csv',index=False)
    boundary={'status':'SPATIAL_ACQUISITION_BOUNDARY_FROZEN','candidate_grids':63131,'selected_acquisition_grids':len(registry),
              'selection':'historical union of eligible mapped forest groups; annual samples always use strictly prior map',
              'minimum_mapped_forest_fraction':.30,'minimum_target_type_fraction_of_grid':.10,'minimum_target_type_area_km2':5,
              'threshold_decision':'predeclared suggested thresholds retained; 20/30/50% audited without ecological response access',
              'signature':signature,'grid_registry_sha256':hash_file(FROZEN/'spatial_grid_registry.parquet'),
              'stage1b_exact_area_regression_max_absolute_m2':deviations,'regression_rows':len(old),
              'crs':str(MAPS[1990][2]),'native_era5_transform':list(ERA)[:6],
              'area_method':AREA_VERSION,'no_data_semantics':'unknown, not confirmed nonforest',
              'full_dataset_status':'FINAL_DATASET_PARTIAL','dataset_frozen':False}
    import yaml
    (FROZEN/'research_boundary.yaml').write_text(yaml.safe_dump(boundary,sort_keys=False),encoding='utf-8')
    save_json(CHECK/'completion.json',boundary)
    print(json.dumps(boundary),flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--workers',type=int,default=8);args=parser.parse_args()
    if os.name=='nt':raise RuntimeError('Stage 1C national processing is assigned to the server')
    CHECK.mkdir(parents=True,exist_ok=True)
    with process_lock(CHECK/'.writer.lock',timeout=1):
        initialize()
        signature=hashlib.sha256(json.dumps({'code':hash_file(__file__),'maps':{y:hash_file(RAW/f'forest_type_cvp/{y}pnf.tif') for y in YEARS},
                   'candidate_sha256':hash_file(META/'forest_candidate_grid.parquet'),'area_method':AREA_VERSION},sort_keys=True).encode()).hexdigest()
        grids=pd.read_parquet(META/'forest_candidate_grid.parquet').sort_values(['grid_row','grid_col']).to_dict('records')
        jobs=[(i//256,grids[i:i+256],signature) for i in range(0,len(grids),256)]
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context('fork')) as pool:
            for done,result in enumerate(pool.map(process_block,jobs),1):
                save_json(CHECK/'progress.json',{'completed_blocks':done,'expected_blocks':len(jobs),'latest':result,'signature':signature})
                print('DOMAIN_BLOCK',done,'/',len(jobs),result,flush=True)
        finalize(signature)

if __name__=='__main__':main()
