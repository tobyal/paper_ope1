"""Derive exact GEE-native ERA5-Land pilot cells from supplied sample points."""
import argparse,json
from pathlib import Path
from ecofm.spatial import grid_from_native_transform
from shapely.geometry import mapping
from shapely.ops import transform
from pyproj import Transformer

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project',required=True); ap.add_argument('--points',required=True)
    ap.add_argument('--output',default='data/raw/pilot_grids.geojson')
    args=ap.parse_args(); points=json.loads(Path(args.points).read_text())
    if not 1<=len(points['features'])<=300: raise ValueError('Pilot only: 1-300 supplied forest/environment-selected points')
    import ee
    ee.Initialize(project=args.project)
    projection=ee.ImageCollection('ECMWF/ERA5_LAND/DAILY_AGGR').first().select('temperature_2m').projection()
    meta=projection.getInfo()
    pixels=ee.Image.pixelCoordinates(projection).sampleRegions(collection=ee.FeatureCollection(points),projection=projection,geometries=False).getInfo()
    to_wgs=Transformer.from_crs(meta['crs'],'EPSG:4326',always_xy=True).transform
    features=[]; seen=set()
    for feat in pixels['features']:
        x,y=int(feat['properties']['x']),int(feat['properties']['y'])
        if (x,y) in seen: continue
        seen.add((x,y)); polygon=transform(to_wgs,grid_from_native_transform(x,y,meta['transform']))
        features.append({'type':'Feature','geometry':mapping(polygon),'properties':{'grid_id':f'GEE_ERA5L_{x}_{y}','native_x':x,'native_y':y,'sampling_basis':'user supplied forest/environment locations, not future loss'}})
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists(): raise FileExistsError(out)
    out.write_text(json.dumps({'type':'FeatureCollection','features':features},indent=2))
    out.with_suffix('.projection.json').write_text(json.dumps(meta,indent=2))
    print('PASS exact native-grid pilot',len(features),out)
if __name__=='__main__': main()
