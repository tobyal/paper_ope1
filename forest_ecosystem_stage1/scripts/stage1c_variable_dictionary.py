"""Document actual schemas and scientific units without inventing unpublished fields."""
import sys,json,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import yaml,pyarrow as pa,pyarrow.parquet as pq
from common import ROOT,META,REPORT,hash_file
from stage1c_native_support import BASE

BASE_UNITS={'temperature_2m':'K','dewpoint_temperature_2m':'K','total_precipitation_sum':'m per day',
 'surface_solar_radiation_downwards_sum':'J m-2 per day','volumetric_soil_water_layer_1':'m3 m-3',
 'volumetric_soil_water_layer_2':'m3 m-3','volumetric_soil_water_layer_3':'m3 m-3','temperature_c':'degree C',
 'precipitation_mm':'mm per source day','solar_radiation_mj':'MJ m-2 per source day','vpd_kpa':'kPa','rootzone_soil_moisture':'m3 m-3'}

def units(name,kind,sif_units):
    if pa.types.is_string(kind) or pa.types.is_large_string(kind):return 'text or ISO-8601 date; see temporal semantics'
    if pa.types.is_boolean(kind):return 'boolean flag'
    if 'fraction' in name or 'share' in name or name.endswith('_tolerance'):return '1'
    if name.endswith(('_m2','_area','_weight_sum')) or name in ['total_grid_area','unknown_or_nodata_area']:return 'm2'
    if name.endswith(('map_year','year')) or name in ['year','previous_forest_map_year']:return 'calendar year'
    if name.endswith('_age_years'):return 'year'
    if 'doy' in name:return 'day of year' if not name.endswith('_weighted_sum') else 'day of year * m2'
    if 'days' in name or name=='pentad':return 'day count' if name!='pentad' else 'calendar pentad index 1..73'
    if name in ['grid_row','grid_col','group_index']:return 'integer identifier/index'
    if 'count' in name or 'contributing_native_cells' in name:return 'count; area-allocated observations may be fractional'
    if name=='longitude':return 'degree east'
    if name=='latitude':return 'degree north'
    for prefix,unit in BASE_UNITS.items():
        if name==prefix or name.startswith(prefix+'_'):
            if name.endswith('_sum') and prefix in ['precipitation_mm','solar_radiation_mj']:return unit.replace('per source day','per pentad')
            return unit
    if 'weighted_sum_of_squares' in name:
        return 'kg2 C2 m-2 per source-composite squared' if 'gpp' in name else 'm2' if 'evi' in name else 'variable unit squared * m2'
    if name.endswith('_weighted_sum'):
        return 'kg C per source composite' if 'gpp' in name else 'm2' if 'evi' in name else 'variable unit * m2'
    if 'evi' in name:return '1'
    if 'gpp' in name:return 'kg C m-2 day-1 (composite rate)' if 'daily_mean' in name else 'kg C m-2 per source composite'
    if name.startswith('sif_dc'):return sif_units
    if name.startswith(('n_area_','n_between_')):return 'source oversampling mean pixel count'
    if name.startswith('cloud_'):return '1'
    if name.startswith('elevation'):return 'm'
    if name.startswith('slope'):return 'degree'
    return 'UNREVIEWED_NUMERIC_FIELD'

def main():
    from stage1c_freeze_guard import require_unfrozen
    require_unfrozen()
    out=META/'final_dataset_v1';sif=json.loads((out/'D10_processing_semantics.json').read_text());sif_units=sif['source_variables'][0]['variables']['sif_dc']['units']
    tables={};unreviewed=[]
    for name in ['forest_grid_attributes','climate_daily','hydrology_pentad','ecological_timeseries','forest_annual_attributes','disturbance_history','sif_validation']:
        fields={};paths=sorted((BASE/name).rglob('*.parquet'));schemas=set()
        for path in paths:
            schema=pq.read_schema(path);signature=str(schema)
            if signature in schemas:continue
            schemas.add(signature)
            for field in schema:
                unit=units(field.name,field.type,sif_units)
                fields[field.name]={'storage_type':str(field.type),'units':unit,'nullable':True,'missing_semantics':'NaN/null retains no valid support or unknown value; processing absence is tracked separately.'}
                if field.name=='post_2020_loss_area_m2' or field.name in [f'loss_code_{i}_area_m2' for i in range(21,26)]:
                    fields[field.name]['temporal_usage']='Original source evidence only; exclude from all 1990-2020 predictors, controls and sample selection because it describes future loss.'
                elif field.name.startswith('loss_code_'):
                    fields[field.name]['temporal_usage']='Original static source classification; only use loss years no later than the observation date. Use annual_loss_area_m2 for the matching annual event.'
                if unit=='UNREVIEWED_NUMERIC_FIELD':unreviewed.append(name+'.'+field.name)
        tables[name]={'published_schema_available':bool(paths),'physical_directory':str((BASE/name).relative_to(ROOT)),'fields':fields,
          'logical_filter':'grid_id in frozen spatial_grid_registry; per-year scientific use additionally requires eligible_at_map_year where applicable'}
    dictionary={'version_state':'DRAFT_NOT_FROZEN','source_code_sha256':hash_file(__file__),'tables':tables,'unreviewed_numeric_fields':sorted(set(unreviewed)),
      'forest_identity':'Strictly earlier CVP map; acquisition union does not define past annual samples; 1990 identity unavailable.',
      'QA':'Original Stage1B strict native masks; no response-based sample filtering or missing-value imputation.',
      'derived_formulas':{'temperature_c':'temperature_2m - 273.15','precipitation_mm':'total_precipitation_sum * 1000',
        'solar_radiation_mj':'surface_solar_radiation_downwards_sum / 1e6',
        'vpd_kpa':'0.6108 exp(17.27 T/(T+237.3)) - 0.6108 exp(17.27 Td/(Td+237.3)); T,Td in Celsius; daily-mean nonlinear approximation',
        'rootzone_soil_moisture':'0.07 layer1 + 0.21 layer2 + 0.72 layer3','gpp_daily_mean':'source composite total / actual 5,6,8-day period; not independent daily measurements'},
      'pentad_rule':'73 bins per calendar year, last bin 5 or 6 days; a variable aggregate is null if any expected day or value is missing.',
      'VPD_source':'https://www.fao.org/4/x0490e/x0490e07.htm',
      'SIF_source_units':sif_units,'SIF_semantics_file':'D10_processing_semantics.json',
      'shared_SIF':'One coarse mixed observation per grid/date; never independent planted/natural measurements.',
      'D5':'NOT_ADOPTED; absent age values must not be replaced with V2 data or fabricated age.'}
    (out/'variable_dictionary.yaml').write_text(yaml.safe_dump(dictionary,allow_unicode=True,sort_keys=False),encoding='utf-8')
    print('VARIABLE_DICTIONARY_WRITTEN',json.dumps(sorted(set(unreviewed))))

if __name__=='__main__':main()
