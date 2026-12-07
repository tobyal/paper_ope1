"""Actual SRTM native-window geometry and metric-slope engineering gate."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import numpy as np,rasterio,shapely
from affine import Affine
from rasterio.windows import Window
from pyproj import Geod
from common import RAW,REPORT,ROOT,save_json,hash_file
from forest_spatial_index import grid_record,forest_pieces,native_weights,cvp_crs
from stage1c_static_geometry import pixel_support,native_slope,ownership_polygon

def main():
    path=RAW/'srtm/N44E127.tif';checks=[]
    grid=grid_record(459,3079) # actual 127.9 E, 44.1 N; fixed before response inspection
    pieces,_=forest_pieces([grid],2000)
    with rasterio.open(path) as ds:
        # Find windows intersecting actual forest geometry; no QA/outcome selection.
        from pyproj import Transformer
        tr=Transformer.from_crs(cvp_crs(),'EPSG:4326',always_xy=True)
        for pi,piece in enumerate(pieces[:3]):
            p=piece['geometry'].representative_point();lon,lat=tr.transform(p.x,p.y);col,row=(~ds.transform)*(lon,lat)
            c0=max(1,min(ds.width-65,int(col)-32));r0=max(1,min(ds.height-65,int(row)-32));win=Window(c0,r0,64,64);af=ds.window_transform(win)
            actual,area=pixel_support(piece['geometry'],af,(64,64));exact,exact_area=pixel_support(piece['geometry'],af,(64,64),exact_all=True)
            fine,fine_area=pixel_support(piece['geometry'],af,(64,64),segment_m=12.5)
            if not np.array_equal(actual,exact) or not np.array_equal(actual,fine):raise ValueError('Native support enumeration unstable')
            error=float(np.max(np.abs(area-exact_area))) if len(area) else 0.
            if not np.allclose(area,exact_area,rtol=1e-6,atol=.001) or not np.allclose(area,fine_area,rtol=1e-7,atol=.001):raise ValueError('Analytic/native CVP area mismatch')
            halo=ds.read(1,window=Window(c0-1,r0-1,66,66)).astype(float);halo[halo==ds.nodata]=np.nan
            slope=native_slope(halo,af);geod=Geod(ellps='WGS84');scalar=[]
            for r,c in [(1,1),(24,37),(50,50)]:
                lon,lat=af*(c+.5,r+.5);dx=geod.inv(lon-af.a,lat,lon+af.a,lat)[2];dy=geod.inv(lon,lat-af.e,lon,lat+af.e)[2]
                gx=(halo[r+1,c+2]-halo[r+1,c])/dx;gy=(halo[r,c+1]-halo[r+2,c+1])/dy
                expected=np.rad2deg(np.arctan(np.hypot(gx,gy))) if np.isfinite(halo[r+1,c+1]) else np.nan
                if not np.isclose(slope[r,c],expected,rtol=1e-9,atol=1e-9,equal_nan=True):raise ValueError('Metric native slope mismatch')
                scalar.append({'row':r,'col':c,'slope_degrees':float(slope[r,c]) if np.isfinite(slope[r,c]) else None})
            checks.append({'window':list(win.flatten()),'native_cells':len(area),'max_cell_area_error_m2':error,'slope_scalar_checks':scalar})
    # Separate software invariant: missing neighbours must not become flat land.
    halo=np.ones((5,5));halo[1,2]=np.nan
    if np.isfinite(native_slope(halo,Affine(1/3600,0,127,0,-1/3600,45))[1,1]):raise ValueError('Missing slope neighbourhood filled')
    save_json(REPORT/'stage1c_static_geometry_gate.json',{'status':'PASS','source_file':str(path),'source_sha256':hash_file(path),'actual_windows':checks,
       'implementation_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_static_geometry.py'),
       'area_method':'Analytic CVP ellipsoid full cells; original CVP projected intersections for boundary cells; 25m inverse-edge enumeration with 12.5m convergence check.',
       'datum_caveat':'CVP Krasovsky datum is unspecified; nominal PROJ transformation, inherited from Stage1B.'})
    print('STATIC_NATIVE_GEOMETRY_PASS',len(checks),flush=True)

if __name__=='__main__':main()
