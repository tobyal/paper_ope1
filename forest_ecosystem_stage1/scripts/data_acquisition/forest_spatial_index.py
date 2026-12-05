"""Geographic matching of CVP classes, ERA5 cells and native MODIS footprints.

All areas use the original CVP equal-area CRS. NoData remains unknown. Forest
identity is a lagged five-year map, not an annual observation or 500 m label.
"""
import argparse,json,math
import numpy as np,pandas as pd,rasterio,shapely
from affine import Affine
from pyproj import Transformer
from shapely.geometry import Polygon,box
from shapely.ops import transform as transform_geometry
from shapely.strtree import STRtree
from rasterio.windows import Window
from common import ROOT,RAW,META,REPORT,save_json,hash_file,log

OUT=ROOT/'data/processed/stage1b';YEARS=[1990,1995,2000,2005,2010,2015,2020]
ERA=Affine(*json.loads((META/'gee_preflight.json').read_text())['datasets']['D2']['projection']['transform'])
GRID_VERSION='era5-native-0.1-origin--180.05-90.05-v1'
AREA_VERSION='cvp-equalarea-intersection-densified-v1'

def map_year(year):
    available=[y for y in YEARS if y<year]
    if not available:raise ValueError('No strictly prior CVP map; annual identity unavailable')
    return max(available)

def grid_id(r,c):return f'era5_r{int(r):04d}_c{int(c):04d}'

def rectangle_poly(af,r,c,height=1,width=1,n=8):
    t=np.linspace(0,1,n+1)
    cc=np.r_[c+width*t,np.full(n+1,c+width),c+width*(1-t),np.full(n+1,c)]
    rr=np.r_[np.full(n+1,r),r+height*t,np.full(n+1,r+height),r+height*(1-t)]
    x,y=af*(cc,rr)
    return Polygon(np.column_stack([x,y]))

def cvp_crs():
    with rasterio.open(RAW/'forest_type_cvp/2000pnf.tif') as ds:return ds.crs

def grid_record(r,c):
    lon,lat=ERA*(c+.5,r+.5)
    p=transform_geometry(Transformer.from_crs('EPSG:4326',cvp_crs(),always_xy=True).transform,rectangle_poly(ERA,r,c))
    return dict(grid_id=grid_id(r,c),longitude=lon,latitude=lat,grid_row=int(r),grid_col=int(c),grid_area_m2=p.area,geometry=p)

def forest_pieces(grids,year):
    """Exact CVP-cell/grid intersections, with densified target-grid boundaries."""
    pieces=[];attributes=[]
    with rasterio.open(RAW/f'forest_type_cvp/{year}pnf.tif') as ds:
        tr=Transformer.from_crs('EPSG:4326',ds.crs,always_xy=True)
        for g in grids:
            poly=transform_geometry(tr.transform,rectangle_poly(ERA,g['grid_row'],g['grid_col']))
            left,bottom,right,top=poly.bounds
            c0,r0=(~ds.transform)*(left,top);c1,r1=(~ds.transform)*(right,bottom)
            c0=max(0,math.floor(c0));r0=max(0,math.floor(r0));c1=min(ds.width,math.ceil(c1));r1=min(ds.height,math.ceil(r1))
            areas={2:0.,33:0.}
            if c1>c0 and r1>r0:
                arr=ds.read(1,window=Window(c0,r0,c1-c0,r1-r0))
                rr,cc=np.where(np.isin(arr,[2,33]))
                for r,c in zip(rr,cc):
                    x0,y0=ds.transform*(c+c0,r+r0);x1,y1=ds.transform*(c+c0+1,r+r0+1)
                    p=poly.intersection(box(x0,y1,x1,y0))
                    if p.area<=1e-6:continue
                    code=int(arr[r,c]);areas[code]+=p.area
                    pieces.append(dict(grid_id=g['grid_id'],forest_type='natural' if code==2 else 'planted',forest_map_year=year,geometry=p))
            total=sum(areas.values());a=poly.area
            attributes.append({k:v for k,v in g.items() if k!='geometry'}|dict(forest_map_year=year,natural_mapped_area=areas[2],planted_mapped_area=areas[33],total_mapped_forest_area=total,unknown_or_nodata_area=max(0,a-total),total_grid_area=a,natural_share_of_mapped_forest=areas[2]/total if total else np.nan,planted_share_of_mapped_forest=areas[33]/total if total else np.nan,mapped_forest_fraction=total/a,area_method=AREA_VERSION))
    return pieces,pd.DataFrame(attributes)

def native_weights(grids,year,transform,crs,shape,cache=True):
    """Sparse exact overlap weights: native MODIS pixel x CVP class x ERA5 grid."""
    import hashlib
    cfg=dict(grids=[g['grid_id'] for g in grids],year=year,cvp_sha=hash_file(RAW/f'forest_type_cvp/{year}pnf.tif'),transform=list(transform)[:6],crs=str(crs),shape=list(shape),method=AREA_VERSION)
    ident=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()
    path=OUT/'forest_grid/weights'/f'{ident}.parquet';proof=path.with_suffix('.json')
    if cache and path.exists() and proof.exists() and json.loads(proof.read_text())['sha256']==hash_file(path):return pd.read_parquet(path),json.loads(proof.read_text())
    pieces,attrs=forest_pieces(grids,year)
    if not pieces:raise ValueError('No mapped forest in requested grids')
    polys=np.array([p['geometry'] for p in pieces],dtype=object);tree=STRtree(polys)
    tr=Transformer.from_crs(crs,cvp_crs(),always_xy=True)
    h,w=shape;rr,cc=np.indices((h,w));rr=rr.ravel();cc=cc.ravel()
    # Densified sides preserve curved transformed pixel edges (8 segments).
    pixels=np.array([transform_geometry(tr.transform,rectangle_poly(transform,int(r),int(c),n=4)) for r,c in zip(rr,cc)],dtype=object)
    pi,fi=tree.query(pixels,predicate='intersects')
    areas=shapely.area(shapely.intersection(pixels[pi],polys[fi]));good=areas>1e-6
    frame=pd.DataFrame([dict(pixel_index=int(i),grid_id=pieces[j]['grid_id'],forest_type=pieces[j]['forest_type'],forest_map_year=year,area_m2=float(a)) for i,j,a in zip(pi[good],fi[good],areas[good])])
    frame=frame.groupby(['pixel_index','grid_id','forest_type','forest_map_year'],as_index=False).area_m2.sum()
    path.parent.mkdir(parents=True,exist_ok=True);frame.to_parquet(path,index=False)
    meta=cfg|dict(index_id=ident,path=str(path),sha256=hash_file(path),rows=len(frame),area_m2=float(frame.area_m2.sum()),forest_identity_resolution_m=1000,datum_transform_caveat='CVP has unspecified Krasovsky datum; PROJ coordinate transform is nominal. No claim of sub-km identity accuracy.')
    save_json(proof,meta)
    return frame,meta

def national_candidates():
    """Conservative acquisition candidates from every native forest-pixel envelope.

    Center allocation areas are planning estimates only; pilot areas are exact.
    This never assigns 2020 identity to historical observations.
    """
    rows=[];union=set()
    for year in YEARS:
        with rasterio.open(RAW/f'forest_type_cvp/{year}pnf.tif') as ds:
            a=ds.read(1);rr,cc=np.where(np.isin(a,[2,33]));codes=a[rr,cc]
            tr=Transformer.from_crs(ds.crs,'EPSG:4326',always_xy=True)
            x,y=ds.transform*(cc+.5,rr+.5);lon,lat=tr.transform(x,y);gc,gr=(~ERA)*(lon,lat);gc=np.floor(gc).astype(int);gr=np.floor(gr).astype(int)
            temp=pd.DataFrame(dict(grid_row=gr,grid_col=gc,forest_type=np.where(codes==2,'natural','planted'))).groupby(['grid_row','grid_col','forest_type']).size().reset_index(name='pixels')
            temp['forest_map_year']=year;temp['center_allocated_area_m2']=temp['pixels']*1e6;rows.append(temp)
            # One-cell dilation conservatively encloses each 1 km pixel footprint
            # at these China latitudes (<0.1 degree). Check corner displacements.
            maxdisp=0
            for dc,dr in [(0,0),(1,0),(0,1),(1,1)]:
                x,y=ds.transform*(cc+dc,rr+dr);ll,tt=tr.transform(x,y);c,r=(~ERA)*(ll,tt)
                maxdisp=max(maxdisp,int(np.abs(np.floor(c).astype(int)-gc).max()),int(np.abs(np.floor(r).astype(int)-gr).max()))
            if maxdisp>1:raise ValueError('Forest pixel envelope exceeds candidate dilation')
            center=set(zip(gr.tolist(),gc.tolist()))
            for dr in [-1,0,1]:
                for dc in [-1,0,1]:union.update((r+dr,c+dc) for r,c in center)
        log('CVP_CANDIDATE_YEAR',year=year,center_cells=len(center),candidate_union=len(union))
    estimates=pd.concat(rows,ignore_index=True);estimates['grid_id']=[grid_id(r,c) for r,c in zip(estimates.grid_row,estimates.grid_col)]
    estimates.to_parquet(META/'forest_candidate_area_estimates.parquet',index=False)
    candidate=pd.DataFrame(sorted(union),columns=['grid_row','grid_col']);candidate['grid_id']=[grid_id(r,c) for r,c in union] if False else [grid_id(r,c) for r,c in zip(candidate.grid_row,candidate.grid_col)]
    candidate['longitude'],candidate['latitude']=ERA*(candidate.grid_col.to_numpy()+.5,candidate.grid_row.to_numpy()+.5)
    candidate['scope']='conservative historical union for acquisition; not analytical forest identity'
    candidate.to_parquet(META/'forest_candidate_grid.parquet',index=False)
    return estimates,candidate

def plan():
    if (META/'forest_candidate_grid.parquet').exists():estimates=pd.read_parquet(META/'forest_candidate_area_estimates.parquet');candidate=pd.read_parquet(META/'forest_candidate_grid.parquet')
    else:estimates,candidate=national_candidates()
    sums=estimates.groupby(['grid_row','grid_col']).center_allocated_area_m2.mean().to_dict()
    # Select adjacent 5 x 5 cells using actual multi-map mapped area within two
    # widely separated forest settings; no outcome or QA based selection.
    domains=[('southeast',[117.5,27.2,119.5,29.5]),('northeast',[127,42,129,45])]
    regions=[];allattrs=[]
    for name,(w,s,e,n) in domains:
        subset=candidate.query('@w<longitude<@e and @s<latitude<@n')
        best=None
        for r,c in zip(subset.grid_row,subset.grid_col):
            cells=[(int(r+dr),int(c+dc)) for dr in range(5) for dc in range(5)]
            score=sum(sums.get(x,0) for x in cells)
            if best is None or score>best[0]:best=(score,cells)
        cells=best[1];grids=[grid_record(r,c) for r,c in cells]
        r0=min(r for r,c in cells);c0=min(c for r,c in cells);west,north=ERA*(c0,r0);east,south=ERA*(c0+5,r0+5)
        region=dict(region_id=name,bbox=[west,south,east,north],grid_ids=[g['grid_id'] for g in grids],grid_row_start=r0,grid_col_start=c0,height=5,width=5,grid_count=25,selection='max multi-map center-allocated forest area in predeclared geographic domain; no response data used')
        regions.append(region)
        for year in YEARS:
            _,attrs=forest_pieces(grids,year);attrs['region_id']=name;allattrs.append(attrs)
    frame=pd.concat(allattrs,ignore_index=True);path=OUT/'forest_grid/forest_spatial_index.parquet';path.parent.mkdir(parents=True,exist_ok=True);frame.to_parquet(path,index=False);frame.to_parquet(META/'forest_spatial_index.parquet',index=False)
    save_json(META/'pilot_regions.json',dict(grid_version=GRID_VERSION,area_version=AREA_VERSION,regions=regions,national_candidate_cells=len(candidate),national_center_forest_cells=estimates.grid_id.nunique(),candidate_is_not_forest_definition=True))
    log('FOREST_REGIONS_SELECTED',regions=regions,national_candidate_cells=len(candidate))

if __name__=='__main__':plan()
