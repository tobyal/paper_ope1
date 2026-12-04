"""Native pixel intersections in equal-area coordinates; categorical values are never interpolated."""
import numpy as np
from pyproj import Transformer,Geod
from shapely.geometry import Polygon,box
from shapely.ops import transform as transform_geometry
from shapely.strtree import STRtree
import rasterio
from rasterio.windows import from_bounds,Window

def covering_window(bounds,transform):
    w=from_bounds(*bounds,transform=transform)
    col=int(np.floor(w.col_off)); row=int(np.floor(w.row_off))
    return Window(col,row,int(np.ceil(w.col_off+w.width))-col,int(np.ceil(w.row_off+w.height))-row)

def grid_from_native_transform(x,y,transform):
    if len(transform)!=6: raise ValueError('Expected actual affine [a,b,c,d,e,f]')
    a,b,c,d,e,f=transform
    return Polygon([(a*u+b*v+c,d*u+e*v+f) for u,v in [(x,y),(x+1,y),(x+1,y+1),(x,y+1)]])

def native_pixel_polygon(affine,row,col):
    return Polygon([affine*(u,v) for u,v in [(col,row),(col+1,row),(col+1,row+1),(col,row+1)]])

def native_forest_overlap_weights(cvp_path,modis_reference_path,grid_wgs84,category_codes):
    """Return per-original-MODIS-pixel PF/NF overlap m2 plus actual grid/type area.

    category_codes must be verified from product documentation before calling.
    This function only reads rasters; pass historical map vintage selected legally.
    """
    if set(category_codes)!={'PF','NF'} or category_codes['PF']==category_codes['NF']:
        raise ValueError('Distinct documented PF/NF category codes required')
    area_crs='EPSG:6933'
    wgs_to_area=Transformer.from_crs('EPSG:4326',area_crs,always_xy=True).transform
    grid=transform_geometry(wgs_to_area,grid_wgs84)
    forests={k:[] for k in category_codes}
    with rasterio.open(cvp_path) as forest,rasterio.open(modis_reference_path) as modis:
        if forest.crs is None or modis.crs is None: raise ValueError('Missing native raster CRS')
        gf=transform_geometry(Transformer.from_crs('EPSG:4326',forest.crs,always_xy=True).transform,grid_wgs84)
        win=covering_window(gf.bounds,forest.transform)
        arr=forest.read(1,window=win,boundless=True,masked=True)
        transform_f=Transformer.from_crs(forest.crs,area_crs,always_xy=True).transform
        for row,col in np.ndindex(arr.shape):
            if np.ma.is_masked(arr[row,col]): continue
            for name,code in category_codes.items():
                if arr[row,col]==code:
                    poly=transform_geometry(transform_f,native_pixel_polygon(forest.transform,row+int(win.row_off),col+int(win.col_off))).intersection(grid)
                    if poly.area>0: forests[name].append(poly)
        trees={k:STRtree(v) if v else None for k,v in forests.items()}
        gm=transform_geometry(Transformer.from_crs('EPSG:4326',modis.crs,always_xy=True).transform,grid_wgs84)
        mw=covering_window(gm.bounds,modis.transform)
        transform_m=Transformer.from_crs(modis.crs,area_crs,always_xy=True).transform
        rows=[]
        for row in range(int(mw.row_off),int(mw.row_off+mw.height)):
            for col in range(int(mw.col_off),int(mw.col_off+mw.width)):
                if not (0<=row<modis.height and 0<=col<modis.width): continue
                poly=transform_geometry(transform_m,native_pixel_polygon(modis.transform,row,col)).intersection(grid)
                if not poly.area: continue
                weights={}
                for name,tree in trees.items():
                    weights[name]=sum(poly.intersection(forests[name][idx]).area for idx in tree.query(poly)) if tree is not None else 0.
                if sum(weights.values())>0: rows.append({'row':row,'col':col,**{k+'_area_m2':v for k,v in weights.items()}})
    return rows,{'grid_area_m2':grid.area,'type_area_m2':{k:sum(p.area for p in v) for k,v in forests.items()},'area_crs':area_crs,'method':'original_CVP_original_MODIS_polygon_intersection'}
