"""Native geographic cell areas with exact CVP boundary intersections.

exactextract enumerates intersecting cells; fully covered cells use the analytic
area of the CVP ellipsoid strip. Partial cells are intersected in the original
CVP equal-area CRS, as in Stage 1B. Geographic polygon edges are densified only
for enumeration, never used as a centre-point forest mask.
"""
import numpy as np,shapely
from affine import Affine
from pyproj import CRS,Transformer,Geod
from shapely.geometry import mapping
from shapely.ops import transform as transform_geometry
from exactextract import exact_extract
from exactextract.raster import NumPyRasterSource
from forest_spatial_index import cvp_crs,rectangle_poly

def geographic_candidates(poly,af,shape,segment_m=25.):
    tr=Transformer.from_crs(cvp_crs(),'EPSG:4326',always_xy=True)
    geographic=transform_geometry(tr.transform,shapely.segmentize(poly,segment_m))
    h,w=shape;west,north=af*(0,0);east,south=af*(w,h)
    # Zero-stride virtual raster: no 40,000 x 40,000 dummy allocation.
    source=NumPyRasterSource(np.broadcast_to(np.array(1,dtype=np.uint8),(h,w)),west,south,east,north)
    result=exact_extract(source,[{'type':'Feature','geometry':mapping(geographic),'properties':{}}],['cell_id','coverage'],output='pandas')
    if not len(result):return np.array([],dtype=np.int64),np.array([],dtype=float)
    return np.asarray(result.iloc[0].cell_id,dtype=np.int64),np.asarray(result.iloc[0].coverage,dtype=float)

def ellipsoid_strip_area(north,south,longitude_width):
    ellipsoid=CRS(cvp_crs()).ellipsoid;a=ellipsoid.semi_major_metre;b=ellipsoid.semi_minor_metre;e=np.sqrt(1-(b/a)**2)
    def integral(latitude):
        s=np.sin(np.deg2rad(latitude))
        return a*a*(1-e*e)*.5*(s/(1-e*e*s*s)+np.arctanh(e*s)/e)
    return np.abs(np.deg2rad(longitude_width)*(integral(north)-integral(south)))

def projected_pixels(af,rows,cols):
    t=np.linspace(0,1,5);dc=np.r_[t,np.ones(5),1-t,np.zeros(5)];dr=np.r_[np.zeros(5),t,np.ones(5),1-t]
    x,y=af*(cols[:,None]+dc,rows[:,None]+dr)
    x,y=Transformer.from_crs('EPSG:4326',cvp_crs(),always_xy=True).transform(x,y)
    return shapely.polygons(np.stack([x,y],axis=-1))

def pixel_support(poly,af,shape,segment_m=25.,exact_all=False):
    if poly.is_empty:return np.array([],dtype=np.int64),np.array([],dtype=float)
    indices,coverage=geographic_candidates(poly,af,shape,segment_m)
    h,w=shape;rows=indices//w;cols=indices%w
    areas=ellipsoid_strip_area(af.f+rows*af.e,af.f+(rows+1)*af.e,abs(af.a))
    partial=coverage<1. if not exact_all else np.ones(len(indices),dtype=bool)
    selected=np.flatnonzero(partial)
    for offset in range(0,len(selected),4096):
        k=selected[offset:offset+4096];pixels=projected_pixels(af,rows[k],cols[k])
        areas[k]=shapely.area(shapely.intersection(pixels,poly))
    positive=areas>1e-6
    return indices[positive],areas[positive]

def ownership_polygon(west,south,east,north):
    af=Affine(east-west,0,west,0,south-north,north)
    return transform_geometry(Transformer.from_crs('EPSG:4326',cvp_crs(),always_xy=True).transform,rectangle_poly(af,0,0,n=256))

def native_slope(halo,af):
    """Central differences in WGS84 geodesic metres; missing neighbours stay NaN."""
    height,width=halo.shape[0]-2,halo.shape[1]-2;lat=af.f+(np.arange(height)+.5)*af.e
    geod=Geod(ellps='WGS84');lon=np.full(height,af.c+.5*af.a)
    dx=geod.inv(lon-af.a,lat,lon+af.a,lat)[2]
    dy=geod.inv(lon,lat-af.e,lon,lat+af.e)[2]
    west,east=halo[1:-1,:-2],halo[1:-1,2:];north,south=halo[:-2,1:-1],halo[2:,1:-1]
    good=np.isfinite(halo[1:-1,1:-1])&np.isfinite(west)&np.isfinite(east)&np.isfinite(north)&np.isfinite(south)
    gradient_x=(east-west)/dx[:,None];gradient_y=(north-south)/dy[:,None]
    return np.where(good,np.rad2deg(np.arctan(np.hypot(gradient_x,gradient_y))),np.nan)
