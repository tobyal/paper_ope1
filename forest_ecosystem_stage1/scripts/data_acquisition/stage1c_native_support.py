"""Shared national MODIS block plan and exact CVP-area sparse weights.

Extends the validated Stage 1B geometry/QA infrastructure. Only geometry
generation is vectorized; intersections are still evaluated in the CVP CRS.
"""
import collections,hashlib,json,math,os
from pathlib import Path
import numpy as np,pandas as pd,rasterio,shapely
from affine import Affine
from pyproj import Transformer
from shapely.strtree import STRtree
from common import ROOT,RAW,META,REPORT,hash_file,save_json
from forest_spatial_index import ERA,AREA_VERSION,GRID_VERSION,cvp_crs,rectangle_poly

BASE=ROOT/'data/processed/final_research_dataset_v1'
STATE=BASE/'quality_control/native_support'
CRS='+proj=sinu +a=6371007.181 +b=6371007.181 +lon_0=0 +units=m'
_MAP_CACHE={}

def identity(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()

def groups():
    path=META/'final_dataset_v1/forest_group_registry.parquet'
    if path.exists():return pd.read_parquet(path)
    cols=['grid_id','natural_eligible','planted_eligible']
    attrs=pd.concat([pd.read_parquet(p,columns=cols) for p in (BASE/'forest_grid_attributes').glob('block=*/part.parquet')],ignore_index=True)
    flags=attrs.groupby('grid_id')[['natural_eligible','planted_eligible']].any();rows=[]
    for kind in ['natural','planted']:
        rows.extend({'grid_id':gid,'forest_type':kind} for gid in flags.index[flags[kind+'_eligible']])
    frame=pd.DataFrame(rows).sort_values(['grid_id','forest_type']).reset_index(drop=True);frame['group_index']=np.arange(len(frame),dtype=np.int32)
    frame.to_parquet(path,index=False,compression='zstd');return frame

def map_support(year):
    if year in _MAP_CACHE:return _MAP_CACHE[year]
    _MAP_CACHE.clear()
    registry=groups()
    attrs=pd.concat([pd.read_parquet(p,filters=[('forest_map_year','==',year)]) for p in (BASE/'forest_grid_attributes').glob('block=*/part.parquet')],ignore_index=True).set_index('grid_id')
    geometries=pd.concat([pd.read_parquet(p,filters=[('forest_map_year','==',year)]) for p in (BASE/'quality_control/forest_geometries').glob('*.parquet')],ignore_index=True).set_index('grid_id')
    rows=[];polys=[]
    for kind in ['natural','planted']:
        subset=registry[registry.forest_type==kind];a=attrs.reindex(subset.grid_id)
        row=subset.copy();row['forest_map_year']=year;row['target_area_m2']=a[kind+'_mapped_area'].to_numpy()
        row['eligible_at_map_year']=a[kind+'_eligible'].to_numpy();row['historical_stability_fraction']=a[kind+'_historical_stability_fraction'].to_numpy()
        row['previous_forest_map_year']=a.previous_forest_map_year.to_numpy();row['mapped_forest_fraction']=a.mapped_forest_fraction.to_numpy()
        row['geometry']=list(shapely.from_wkb(geometries.reindex(subset.grid_id)[kind+'_wkb'].to_numpy()))
        rows.append(row)
    frame=pd.concat(rows,ignore_index=True).sort_values('group_index').reset_index(drop=True)
    if not np.array_equal(frame.group_index,np.arange(len(frame))):raise ValueError('Forest group registry is not contiguous')
    _MAP_CACHE[year]=frame;return frame

def build_plan():
    path=STATE/'national_modis_blocks.json';STATE.mkdir(parents=True,exist_ok=True)
    grid_path=META/'final_dataset_v1/spatial_grid_registry.parquet';gridsha=hash_file(grid_path)
    if path.exists():
        plan=json.loads(path.read_text())
        if plan['grid_registry_sha256']!=gridsha:raise ValueError('National native block domain changed')
        return plan
    grid=pd.read_parquet(grid_path);pre=json.loads((META/'gee_preflight.json').read_text())['datasets']['D6']['projection']
    global_af=Affine(*pre['transform']);tr=Transformer.from_crs('EPSG:4326',CRS,always_xy=True)
    cells=collections.defaultdict(set)
    for g in grid.itertuples():
        coords=np.asarray(rectangle_poly(ERA,g.grid_row,g.grid_col).exterior.coords);x,y=tr.transform(coords[:,0],coords[:,1]);c,r=(~global_af)*(x,y)
        # Conservative native bounding windows; exact forest pieces are applied
        # later, so this buffer cannot define the scientific sample.
        r0=max(0,math.floor(r.min())-1);r1=min(43200,math.ceil(r.max())+1)
        c0=max(0,math.floor(c.min())-1);c1=min(86400,math.ceil(c.max())+1)
        for v in range(r0//2400,(r1-1)//2400+1):
            for h in range(c0//2400,(c1-1)//2400+1):
                for by in range(max(0,r0-v*2400)//512,(min(2400,r1-v*2400)-1)//512+1):
                    for bx in range(max(0,c0-h*2400)//512,(min(2400,c1-h*2400)-1)//512+1):cells[(h,v,by,bx)].add(g.grid_id)
    templates={}
    for item in json.loads((META/'MODIS_national_tile_probe.json').read_text())['features']:
        p=item['properties'];templates[(int(p['modis:horizontal-tile']),int(p['modis:vertical-tile']))]=p
    blocks=[]
    for (h,v,by,bx),ids in sorted(cells.items()):
        template=templates.get((h,v))
        if template is None:raise ValueError('Observed MODIS geometry template missing for '+str((h,v)))
        r0=by*512;c0=bx*512;height=min(512,2400-r0);width=min(512,2400-c0)
        af=Affine(*template['proj:transform'])*Affine.translation(c0,r0)
        blocks.append({'block_id':f'h{h:02d}v{v:02d}_r{r0:04d}_c{c0:04d}','h':h,'v':v,'window':[c0,r0,width,height],
                       'affine':list(af)[:6],'shape':[height,width],'crs':template['proj:wkt2'],'grid_ids':sorted(ids)})
    plan={'grid_registry_sha256':gridsha,'forest_group_registry_sha256':hash_file(META/'final_dataset_v1/forest_group_registry.parquet') if (META/'final_dataset_v1/forest_group_registry.parquet').exists() else None,
          'blocks':blocks,'block_count':len(blocks),'tile_count':len({(b['h'],b['v']) for b in blocks}),
          'bbox':[float(grid.longitude.min()-.05),float(grid.latitude.min()-.05),float(grid.longitude.max()+.05),float(grid.latitude.max()+.05)],
          'method':'all frozen grids; disjoint per-tile 512 native pixel blocks; no ecological outcome selection'}
    save_json(path,plan);return plan

def weights(block,year):
    table=map_support(year);selected=table[table.grid_id.isin(block['grid_ids'])&(table.target_area_m2>0)]
    signature=identity({'block':block,'year':year,'cvp':hash_file(RAW/f'forest_type_cvp/{year}pnf.tif'),
                         'groups':hash_file(META/'final_dataset_v1/forest_group_registry.parquet'),'code':hash_file(__file__),'area_method':AREA_VERSION})
    path=STATE/'weights'/f'forest_map_year={year}'/(block['block_id']+'.parquet');proof=path.with_suffix('.json')
    if proof.exists():
        old=json.loads(proof.read_text())
        if old['identity']!=signature or hash_file(path)!=old['sha256']:raise ValueError('Native weight checkpoint changed')
        return pd.read_parquet(path),old
    polygons=selected.geometry.to_numpy();global_ids=selected.group_index.to_numpy();tree=STRtree(polygons)
    tr=Transformer.from_crs(block['crs'],cvp_crs(),always_xy=True);af=Affine(*block['affine']);h,w=block['shape']
    # Same 4-segment native pixel edges as Stage 1B native_weights.
    t=np.linspace(0,1,5);dc=np.r_[t,np.ones(5),1-t,np.zeros(5)];dr=np.r_[np.zeros(5),t,np.ones(5),1-t]
    records=[]
    for offset in range(0,h*w,8192):
        pixel=np.arange(offset,min(h*w,offset+8192));r=pixel//w;c=pixel%w
        x,y=af*(c[:,None]+dc[None,:],r[:,None]+dr[None,:]);xx,yy=tr.transform(x,y)
        native=shapely.polygons(np.stack([xx,yy],axis=-1))
        pi,gi=tree.query(native,predicate='intersects')
        if not len(pi):continue
        a=shapely.area(shapely.intersection(native[pi],polygons[gi]));good=a>1e-6
        records.append(pd.DataFrame({'pixel_index':pixel[pi[good]].astype(np.int32),'group_index':global_ids[gi[good]].astype(np.int32),'area_m2':a[good]}))
    frame=pd.concat(records,ignore_index=True) if records else pd.DataFrame({'pixel_index':pd.Series(dtype='int32'),'group_index':pd.Series(dtype='int32'),'area_m2':pd.Series(dtype=float)})
    if frame.duplicated(['pixel_index','group_index']).any():raise ValueError('Repeated native pixel/group intersection')
    area=frame.groupby('group_index').area_m2.sum()
    if (area>table.set_index('group_index').loc[area.index,'target_area_m2']+1e-3).any():raise ValueError('Native weight area exceeds target')
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
    result={'identity':signature,'sha256':hash_file(path),'path':str(path.relative_to(ROOT)),'rows':len(frame),'mapped_area_m2':float(frame.area_m2.sum()),
            'method':AREA_VERSION,'native_edges_densification_segments':4,'forest_edges_from':'national exact CVP area overlay','no_resampling':True}
    save_json(proof,result);return frame,result

if __name__=='__main__':
    g=groups();plan=build_plan();print(json.dumps({'groups':len(g),'natural':int(g.forest_type.eq('natural').sum()),'planted':int(g.forest_type.eq('planted').sum()),'blocks':plan['block_count'],'tiles':plan['tile_count']}),flush=True)
