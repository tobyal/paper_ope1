"""Bounded one-year GEE exports; explicit --submit and existing project required.

Grid GeoJSON must describe the verified ERA5-Land cells, with grid_id. No guessed
0.1-degree centres, no automatic national export, no guessed CVP categories.
"""
import argparse,json
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--project',required=True); p.add_argument('--grid-file',required=True)
    p.add_argument('--year',type=int,required=True); p.add_argument('--kind',choices=['climate','modis','dem'],required=True)
    p.add_argument('--cvp-asset'); p.add_argument('--cvp-codes'); p.add_argument('--map-year',type=int)
    p.add_argument('--dry-run',action='store_true'); p.add_argument('--submit',action='store_true')
    args=p.parse_args()
    if not 1981<=args.year<=2020: p.error('Research/reference years only: 1981-2020')
    geo=json.loads(Path(args.grid_file).read_text())
    if not 1<=len(geo['features'])<=300: p.error('Only 1-300 explicitly supplied pilot grids allowed')
    if args.kind=='modis' and (not args.cvp_asset or not args.cvp_codes or args.map_year is None or args.map_year>args.year): p.error('Documented CVP asset, codes and map_year<=year required')
    plan={'project':args.project,'grids':len(geo['features']),'year':args.year,'kind':args.kind,'submit':args.submit,'destination':'existing user Google Drive, EcoFM_exports','notes':'Verify grid polygons against actual projection before any export. No classification values are inferred.'}
    print(json.dumps(plan,indent=2))
    if args.dry_run or not args.submit: return
    import ee
    ee.Initialize(project=args.project)
    grids=ee.FeatureCollection(geo)
    start=f'{args.year}-01-01'; end=f'{args.year+1}-01-01'
    climate=ee.ImageCollection('ECMWF/ERA5_LAND/DAILY_AGGR')
    projection=climate.first().select('temperature_2m').projection()
    # Persist exact GEE projection; compare this to the pilot grid boundary source.
    Path('data/manifests').mkdir(parents=True,exist_ok=True)
    Path('data/manifests/gee_projection.json').write_text(json.dumps(projection.getInfo(),indent=2))
    if args.kind=='climate':
        bands=['volumetric_soil_water_layer_1','volumetric_soil_water_layer_2','volumetric_soil_water_layer_3','total_precipitation_sum','temperature_2m','dewpoint_temperature_2m','surface_solar_radiation_downwards_sum']
        def extract(img):
            # Exactly one centre per verified cell, not a mixed average across cells.
            centres=grids.map(lambda f:ee.Feature(f.geometry().centroid(1),{'grid_id':f.get('grid_id')}))
            return img.select(bands).reduceRegions(collection=centres,reducer=ee.Reducer.first(),crs=projection,scale=projection.nominalScale()).map(lambda f:f.set('date',img.date().format('YYYY-MM-dd')))
        table=climate.filterDate(start,end).map(extract).flatten()
    elif args.kind=='dem':
        dem=ee.Image('USGS/SRTMGL1_003'); terrain=dem.select('elevation').addBands(ee.Terrain.slope(dem).rename('slope_deg'))
        table=terrain.reduceRegions(collection=grids,reducer=ee.Reducer.mean(),scale=30).map(lambda f:f.set('source_id','SRTMGL1_003'))
    else:
        codes=json.loads(Path(args.cvp_codes).read_text())
        if set(codes.get('categories',{}))!={'PF','NF'} or not codes.get('documentation_sha256'): raise ValueError('Explicit PF/NF codes plus documentation hash required')
        forest=ee.Image(args.cvp_asset).select(0)
        modis=ee.ImageCollection('MODIS/061/MOD13Q1').filterDate(start,end)
        def extract(img):
            detail=img.select('DetailedQA'); valid=img.select('SummaryQA').eq(0).And(detail.bitwiseAnd((1<<10)|(1<<14)|(1<<15)).eq(0))
            valid=valid.And(img.select('EVI').gte(-2000)).And(img.select('EVI').lte(10000))
            all_rows=ee.FeatureCollection([])
            for kind,code in codes['categories'].items():
                # The selected CVP mask is nearest-neighbour categorical sampling.
                # Exact fractional overlap aggregation should be performed locally for
                # boundary-sensitive final cohorts; this export records its pixel support.
                mask=forest.eq(int(code)); area=ee.Image.pixelArea().updateMask(mask)
                good=area.updateMask(valid)
                bands=area.rename('forest_area_m2').addBands(good.rename('valid_area_m2')).addBands(img.select('EVI').multiply(.0001).multiply(good).rename('evi_area_sum')).addBands(img.select('NDVI').multiply(.0001).multiply(good).rename('ndvi_area_sum')).addBands(ee.Image(1).updateMask(mask).updateMask(valid).rename('valid_pixels'))
                rows=bands.reduceRegions(collection=grids,reducer=ee.Reducer.sum(),crs=img.select('EVI').projection(),scale=250)
                rows=rows.map(lambda f:f.set({'forest_type':kind,'map_year':args.map_year,'slot_start':img.date().format('YYYY-MM-dd'),'source_id':'MOD13Q1_061_CVP','mask_method':'nearest_categorical_at_MODIS_support; boundary_sensitivity_required'}))
                all_rows=all_rows.merge(rows)
            return all_rows
        table=modis.map(extract).flatten()
    task=ee.batch.Export.table.toDrive(collection=table,description=f'EcoFM_{args.kind}_{args.year}',folder='EcoFM_exports',fileFormat='CSV')
    task.start(); print(json.dumps({'task_id':task.id,'status':task.status()},default=str))
if __name__=='__main__': main()
