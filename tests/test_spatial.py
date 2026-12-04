import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box
from ecofm.spatial import native_forest_overlap_weights,grid_from_native_transform

def test_native_grid_transform():
    p=grid_from_native_transform(2,3,[.1,0,100,0,-.1,40])
    assert np.allclose(p.bounds,[100.2,39.6,100.3,39.7])

def test_original_pixel_area_overlap_not_resampled_count(tmp_path):
    forest=tmp_path/'forest.tif'; modis=tmp_path/'modis.tif'
    with rasterio.open(forest,'w',driver='GTiff',height=1,width=2,count=1,dtype='uint8',crs='EPSG:4326',transform=from_origin(110,30,.02,.02),nodata=255) as f: f.write(np.array([[[1,2]]],dtype='uint8'))
    with rasterio.open(modis,'w',driver='GTiff',height=2,width=4,count=1,dtype='int16',crs='EPSG:4326',transform=from_origin(110,30,.01,.01),nodata=-3000) as f: f.write(np.ones((1,2,4),dtype='int16')*5000)
    rows,meta=native_forest_overlap_weights(forest,modis,box(110,29.98,110.04,30),{'PF':1,'NF':2})
    assert len(rows)==8
    assert np.isclose(sum(x['PF_area_m2'] for x in rows),meta['type_area_m2']['PF'])
    assert np.isclose(sum(x['NF_area_m2'] for x in rows),meta['type_area_m2']['NF'])
    assert np.isclose(sum(meta['type_area_m2'].values()),meta['grid_area_m2'])
