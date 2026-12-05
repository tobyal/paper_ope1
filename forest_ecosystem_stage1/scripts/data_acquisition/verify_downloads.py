"""Native data format/metadata inspection, without resampling or ecological inference."""
import json,math
import numpy as np,rasterio,netCDF4
from rasterio.windows import Window
from common import *

def raster_info(path):
    with rasterio.open(path) as ds:
        window=Window(max(0,ds.width//2-32),max(0,ds.height//2-32),min(64,ds.width),min(64,ds.height))
        sample=ds.read(window=window,masked=True)
        return {'driver':ds.driver,'width':ds.width,'height':ds.height,'bands':ds.count,'dtypes':ds.dtypes,'crs_wkt':ds.crs.to_wkt() if ds.crs else None,'transform':list(ds.transform)[:6],'bounds':list(ds.bounds),'resolution':list(ds.res),'nodata':[float(v) if v is not None and math.isfinite(v) else str(v) for v in ds.nodatavals],'scales':list(ds.scales),'offsets':list(ds.offsets),'units':list(ds.units),'band_descriptions':list(ds.descriptions),'tags':ds.tags(),'sample_unique_raw_values':np.unique(sample.compressed())[:100].tolist(),'sample_valid_pixels':int(sample.count()),'no_resampling':True}

def netcdf_info(path):
    with netCDF4.Dataset(path) as ds:
        variables={}
        for name,v in ds.variables.items():
            attrs={k:v.getncattr(k) for k in v.ncattrs() if k in ['units','calendar','scale_factor','add_offset','_FillValue','missing_value','long_name','standard_name','grid_mapping','valid_min','valid_max','valid_range']}
            attrs={k:x.tolist() if isinstance(x,np.ndarray) else x.item() if isinstance(x,np.generic) else x for k,x in attrs.items()}
            for k,x in list(attrs.items()):
                if isinstance(x,float) and not np.isfinite(x):attrs[k]=str(x)
            entry={'shape':list(v.shape),'dtype':str(v.dtype),'dimensions':v.dimensions,'attrs':attrs}
            if name.lower() in ['time','date','day','doy'] and v.ndim==1:
                entry['first_raw']=v[:1].tolist();entry['last_raw']=v[-1:].tolist()
                if 'since' in str(attrs.get('units','')):
                    times=netCDF4.num2date(v[:],v.units,getattr(v,'calendar','standard'));entry.update(actual_start=str(times[0]),actual_end=str(times[-1]),time_count=len(times),unique_time_count=len(set(str(x) for x in times)))
            if name.lower() in ['lat','latitude','lon','longitude'] and v.ndim==1:entry.update(first=float(v[0]),last=float(v[-1]),mean_step=float(np.diff(v[:]).mean()))
            # Force a real read from every variable, without materializing global fields.
            if v.ndim:v[tuple(slice(0,min(2,n)) for n in v.shape)]
            variables[name]=entry
        return {'format':ds.data_model,'dimensions':{k:len(v) for k,v in ds.dimensions.items()},'variables':variables,'global_attributes':{k:str(ds.getncattr(k)) for k in ds.ncattrs()}}

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('path');a=p.parse_args();print(json.dumps(netcdf_info(a.path) if Path(a.path).suffix.lower() in ['.nc','.nc4'] else raster_info(a.path),ensure_ascii=False,default=str))
