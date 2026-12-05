"""Read-only native raster inventory, QC counts, source semantics and reuse audit."""
import csv,json,collections,math
import numpy as np,pandas as pd,rasterio
from common import *

def legacy_forest_tiles():
    rows=[]
    for p in sorted((RAW/'forest_type/extracted_2020').rglob('*.tif')):
        with rasterio.open(p) as ds:
            rows.append({'path':str(p),'filename':p.name,'bytes':p.stat().st_size,'year':2020,'west':ds.bounds.left,'east':ds.bounds.right,'south':ds.bounds.bottom,'north':ds.bounds.top,'crs':ds.crs.to_string(),'width':ds.width,'height':ds.height,'x_resolution':ds.res[0],'y_resolution':ds.res[1],'nodata':ds.nodata,'status':'SAMPLE_VERIFIED','category_mapping_status':'CLASS_MAPPING_PENDING'})
    pd.DataFrame(rows).to_csv(META/'D1_legacy_2020_native_tile_inventory.csv',index=False)
    if len(rows)!=3516:raise ValueError('Extracted 2020 archive raster count changed')
    # Tile envelopes describe only the publisher's raster coverage. They are NOT a PF/NF mask.
    save_json(META/'D1_legacy_native_footprint.json',{'dataset':'D1_legacy','status':'DEPRECATED','tiles':len(rows),'bounds':[min(x['west'] for x in rows),min(x['south'] for x in rows),max(x['east'] for x in rows),max(x['north'] for x in rows)],'selection_use':'historical audit only; prohibited for active planning','native_crs':sorted(set(x['crs'] for x in rows)),'native_resolutions':sorted(set((x['x_resolution'],x['y_resolution']) for x in rows))})
    return rows

def quality():
    rows=[]
    for dataset in ['D3','D4','D8']:
        for proof in (RAW/REGISTRY[dataset]['output']).rglob('*.verified.json'):
            j=json.loads(proof.read_text(encoding='utf-8'));key=j['source_asset']
            with rasterio.open(j['path']) as ds:
                data=ds.read(1,masked=True);values=data.compressed();histogram=None
                row={'dataset':dataset,'source_item':j['source_item'],'asset':key,'native_pixels':data.size,'nodata_pixels':int(np.ma.getmaskarray(data).sum()),'valid_pixels':int(data.count()),'minimum_raw':int(values.min()) if len(values) else None,'maximum_raw':int(values.max()) if len(values) else None,'qa_filter_applied':False,'scaling_applied':False}
                if key in ['Psn_QC_500m','QA','sur_refl_qc_500m','sur_refl_state_500m']:
                    histogram={int(k):int(v) for k,v in zip(*np.unique(values,return_counts=True))};row['raw_qc_histogram']=json.dumps(histogram)
                if key=='Psn_QC_500m':row.update(modland_bit0_zero=int(((values&1)==0).sum()),sensor_bit1_terra=int((((values>>1)&1)==0).sum()))
                if key=='sur_refl_qc_500m':row['modland_bits0_1_zero']=int(((values&3)==0).sum())
                if key=='sur_refl_day_of_year':row['invalid_doy_values']=int(((values<1)|(values>366)).sum())
                rows.append(row)
    pd.DataFrame(rows).to_csv(REPORT/'native_sample_quality.csv',index=False)
    # Existing data are inventoried, not merged or silently substituted.
    old=Path(CFG['existing_project_root']);reuse=[
        {'path':str(old/'reports/round2a_full/national_forest_grid_inventory.parquet'),'role':'prior CVP derived grid inventory','eligible_for_stage1_raw_reuse':False,'reason':'Stage 1B recomputes area denominators and historical union from the seven independently verified native CVP grids'},
        {'path':str(old/'data/raw/round2a'),'role':'old ERA5/MOD13Q1/CVP files','eligible_for_stage1_raw_reuse':False,'reason':'MOD13Q1 is not MOD09A1; no replacement. ERA5 may be reused only after source-variable/time/native-affine/hash checks'},
        {'path':'F:/codex_data/paper_ope1/round2a_full/raw/era5','role':'earlier verified ERA5 quarterly windows','eligible_for_stage1_raw_reuse':True,'reason':'1981 windows may serve D2; 2024 data are outside this stage period; files remain in their old location'},
        {'path':CFG['python_runtime'],'role':'existing Python 3.12 runtime with GEE/raster/NetCDF libraries','eligible_for_stage1_raw_reuse':True,'reason':'Runtime reused without changing old project code or data'}]
    pd.DataFrame(reuse).to_csv(REPORT/'existing_reusable_assets.csv',index=False)
    reused=[]
    for p in Path('F:/codex_data/paper_ope1/round2a_full/raw/era5').glob('*/*.validated.json'):
        j=json.loads(p.read_text(encoding='utf-8'))
        if not 1981<=j['year']<=2020 or not set(REGISTRY['D2']['bands'])<=set(j['bands']):continue
        if Path(j['output']).exists() and hash_file(j['output'])==j['sha256']:
            reused.append({'dataset':'D2','path':j['output'],'sha256':j['sha256'],'bytes':j['bytes'],'start':j['start'],'end_exclusive':j['end_exclusive'],'bands_available':j['bands'],'required_bands':REGISTRY['D2']['bands'],'usage':'read_only_external_reference','native_crs':j['crs'],'native_affine':j['crs_transform'],'dimensions':j['dimensions'],'status':'SAMPLE_VERIFIED'})
    save_json(META/'D2_reusable_external_files.json',reused)

def gee_quality():
    rows=[]
    definitions=yaml.safe_load((META/'categorical_definitions.yaml').read_text(encoding='utf-8'))['D6']
    for dataset in ['D2','D6']:
        for p in sorted((RAW/REGISTRY[dataset]['output']).glob('*.tif')):
            with rasterio.open(p) as ds:
                for band in range(1,ds.count+1):
                    a=ds.read(band,masked=True);values=a.compressed();name=ds.descriptions[band-1]
                    row={'dataset':dataset,'filename':p.name,'band':name,'native_pixels':a.size,'valid_pixels':int(a.count()),'nodata_pixels':int(np.ma.getmaskarray(a).sum()),'nonfinite_nonfill_pixels':int((~np.isfinite(values)).sum()),'min_raw':float(values.min()) if len(values) else None,'max_raw':float(values.max()) if len(values) else None,'export_fill_value':ds.nodatavals[band-1],'values_modified':False}
                    if dataset=='D6':
                        key='LC_Type1' if name.endswith('LC_Type1') else 'QC'
                        row['unknown_class_values']=json.dumps(sorted(set(int(x) for x in np.unique(values))-set(definitions[key])))
                        row['raw_class_histogram']=json.dumps({int(k):int(v) for k,v in zip(*np.unique(values,return_counts=True))})
                    rows.append(row)
    pd.DataFrame(rows).to_csv(REPORT/'gee_native_sample_quality.csv',index=False)
    log('GEE_NATIVE_QUALITY_CHECKED',bands=len(rows),unknown_class_rows=sum(x.get('unknown_class_values','[]')!='[]' for x in rows),nonfinite_nonfill_pixels=sum(x['nonfinite_nonfill_pixels'] for x in rows))

if __name__=='__main__':quality();gee_quality();log('NATIVE_AUDIT_COMPLETE',active_forest_product='CVP_v1_1km')
