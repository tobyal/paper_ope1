"""Import validated, area-resolved pilot exports into the strict three-table contract."""
import argparse,json
from pathlib import Path
import numpy as np
import pandas as pd
from ecofm.config import ROOT,digest
from ecofm.data import root_moisture,vpd,make_pentads,hydro_slots,validate_table

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--samples',required=True,help='Verified samples CSV with original-area fractions, map year, CRS, CVP source')
    ap.add_argument('--hydro',required=True,help='Glob for GEE daily climate CSVs, reference+study years')
    ap.add_argument('--modis',required=True,help='Glob for area-resolved MOD13Q1_061/CVP composite CSVs')
    ap.add_argument('--provenance',required=True,help='JSON recording verified product versions, units, CRS and CVP code-documentation hash')
    ap.add_argument('--output',default=str(ROOT/'data/processed/real'))
    args=ap.parse_args(); import glob
    proof=json.loads(Path(args.provenance).read_text())
    if proof.get('modis_collection')!='061' or not proof.get('cvp_documentation_sha256') or not proof.get('grid_projection_verified'):
        raise ValueError('Verified collection 061, CVP coding documentation and exact grid alignment required')
    samples=pd.read_csv(args.samples)
    required=['sample_id','grid_id','forest_type','map_year','mask_version','lon','lat','area_km2','forest_fraction','elevation_m','slope_deg','climate_stratum','crs','source_id']
    if not set(required)<=set(samples): raise ValueError(f'Missing sample fields: {set(required)-set(samples)}')
    samples['forest_code']=samples.forest_type.map({'PF':1,'NF':0})
    if not samples.sample_id.eq(samples.grid_id.astype(str)+'_'+samples.forest_type).all(): raise ValueError('sample_id must equal grid_id_forest_type for this importer')
    samples['block_id']=(np.floor(samples.lon/2).astype(int).astype(str)+'_'+np.floor(samples.lat/2).astype(int).astype(str))
    samples=samples.loc[samples.forest_fraction>=.2].copy(); samples['data_mode']='real'
    def read(pattern):
        files=sorted(glob.glob(pattern))
        if not files: raise FileNotFoundError(pattern)
        return pd.concat([pd.read_csv(f) for f in files],ignore_index=True),files
    daily,hydro_files=read(args.hydro)
    mapping={'volumetric_soil_water_layer_1':'sm1','volumetric_soil_water_layer_2':'sm2','volumetric_soil_water_layer_3':'sm3','total_precipitation_sum':'pre_m','temperature_2m':'t_k','dewpoint_temperature_2m':'td_k','surface_solar_radiation_downwards_sum':'ssrd_j'}
    daily=daily.rename(columns=mapping); daily['date']=pd.to_datetime(daily.date)
    daily['sm_0_100']=root_moisture(daily.sm1,daily.sm2,daily.sm3)
    daily['pre_mm']=daily.pre_m*1000; daily['t_c']=daily.t_k-273.15; daily['dewpoint_c']=daily.td_k-273.15
    daily['vpd_kpa']=vpd(daily.t_c,daily.dewpoint_c); daily['ssrd_mj']=daily.ssrd_j/1e6
    daily['qa']=daily.sm_0_100.notna()&daily.pre_mm.ge(0)&daily.ssrd_mj.ge(0)
    daily.loc[daily.pre_mm<0,'pre_mm']=np.nan; daily.loc[daily.ssrd_mj<0,'ssrd_mj']=np.nan
    daily['vpd_method']='daily_mean_approximation'; daily['data_mode']='real'; daily['source_id']='ERA5_LAND_DAILY_AGGR'
    pent=make_pentads(daily); slots=hydro_slots(daily,pent)
    modis,modis_files=read(args.modis); modis['slot_start']=pd.to_datetime(modis.slot_start)
    if not set(['valid_area_m2','forest_area_m2','evi_area_sum','ndvi_area_sum','valid_pixels','map_year'])<=set(modis): raise ValueError('Missing true area/QA/year provenance; not inferred from reprojected counts')
    modis['qa_fraction']=modis.valid_area_m2/modis.forest_area_m2
    if (modis.qa_fraction>1.000001).any(): raise ValueError('Invalid area coverage >100%')
    good=modis.qa_fraction.ge(.6)&modis.valid_pixels.gt(0)&modis.map_year.le(modis.slot_start.dt.year)
    modis['evi']=np.where(good,modis.evi_area_sum/modis.valid_area_m2,np.nan)
    modis['ndvi']=np.where(good,modis.ndvi_area_sum/modis.valid_area_m2,np.nan)
    modis['evi_valid']=good; modis['ndvi_valid']=good
    modis['sample_id']=modis.grid_id.astype(str)+'_'+modis.forest_type
    skeleton=samples[['sample_id','grid_id']].merge(slots,on='grid_id')
    selected=['sample_id','slot_start','evi','ndvi','evi_valid','ndvi_valid','qa_fraction']
    series=skeleton.merge(modis[selected],on=['sample_id','slot_start'],how='left',validate='one_to_one')
    series[['evi_valid','ndvi_valid']]=series[['evi_valid','ndvi_valid']].fillna(False).astype(bool)
    series['data_mode']='real'; series['source_id']='MOD13Q1_061_CVP_ERA5_LAND'
    for df,key in [(samples,['sample_id']),(daily,['grid_id','date']),(series,['sample_id','slot_id'])]: validate_table(df,key,'real')
    output=Path(args.output); output.mkdir(parents=True,exist_ok=True)
    for name,df in [('samples',samples),('hydro_daily',daily),('eco_series',series)]:
        target=output/(name+'.parquet')
        if target.exists(): raise FileExistsError(f'Will not overwrite raw/processed input: {target}; choose versioned output')
        df.to_parquet(target,index=False)
    (output/'import_manifest.json').write_text(json.dumps({'data_mode':'real','provenance':proof,'source_files':{f:digest(Path(f)) for f in hydro_files+modis_files+[args.samples,args.provenance]},'counts':{'samples':len(samples),'daily':len(daily),'slots':len(series)}},indent=2))
    print('PASS: imported verified real tables',output)
if __name__=='__main__': main()
