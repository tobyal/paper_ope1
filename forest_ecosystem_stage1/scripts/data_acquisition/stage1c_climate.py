"""National native ERA5 daily acquisition, legacy reuse, and complete pentads.

One sequential GEE pipeline, <=896 bands and <32 MiB uncompressed per request.
Outputs are the checkpoint payloads themselves: no duplicate SQLite blob mirror.
"""
import datetime as dt, hashlib, json, os, shutil, time
from pathlib import Path
import numpy as np,pandas as pd,rasterio,ee,yaml
from affine import Affine
from rasterio.io import MemoryFile
import common
from common import ROOT,META,RAW,REPORT,hash_file,save_json,process_lock,safe_error
from forest_spatial_index import ERA,GRID_VERSION
from server_gee import initialize,download_native

BASE=ROOT/'data/processed/final_research_dataset_v1'
STATE=BASE/'quality_control/climate'
BANDS=common.REGISTRY['D2']['bands']
DERIVED=['temperature_c','precipitation_mm','solar_radiation_mj','vpd_kpa','rootzone_soil_moisture']
SCIENTIFIC_REVISION='4d79996bf1d48164464b21da46c584e23673cc72d85e66abed6c42bb93104fdd'

def derive(frame):
    f=frame.copy();f['temperature_c']=f.temperature_2m-273.15
    f['precipitation_mm']=f.total_precipitation_sum*1000
    f['solar_radiation_mj']=f.surface_solar_radiation_downwards_sum/1e6
    t=f.temperature_c;dew=f.dewpoint_temperature_2m-273.15
    f['vpd_kpa']=.6108*np.exp(17.27*t/(t+237.3))-.6108*np.exp(17.27*dew/(dew+237.3))
    f['rootzone_soil_moisture']=.07*f.volumetric_soil_water_layer_1+.21*f.volumetric_soil_water_layer_2+.72*f.volumetric_soil_water_layer_3
    f['source_values_complete']=f[BANDS].notna().all(axis=1)
    return f

def pentads_reference(f,year):
    """73 fixed calendar-year pentads; final pentad is 5 or 6 days.

    Each field's aggregate is null unless every expected day is present and
    nonmissing. Observed counts are retained; no hidden partial-period means.
    """
    f=f.copy();dates=pd.to_datetime(f.date);f['pentad']=np.minimum((dates.dt.dayofyear-1)//5+1,73)
    n=(dt.date(year+1,1,1)-dt.date(year,1,1)).days
    rows=[]
    for (gid,p),g in f.groupby(['grid_id','pentad'],sort=True):
        start=dt.date(year,1,1)+dt.timedelta(days=(int(p)-1)*5)
        expected=(n-360) if p==73 else 5
        end=start+dt.timedelta(days=expected-1)
        row={'grid_id':gid,'date':str(start),'period_start':str(start),'period_end':str(end),'period_days':expected,
             'pentad':int(p),'observed_calendar_days':g.date.nunique(),'calendar_complete':g.date.nunique()==expected}
        for col in BANDS+DERIVED:
            count=int(g[col].count());row[col+'_valid_days']=count
            row[col+'_mean']=float(g[col].mean()) if row['calendar_complete'] and count==expected else np.nan
        for col in ['precipitation_mm','solar_radiation_mj']:
            row[col+'_sum']=float(g[col].sum()) if row['calendar_complete'] and g[col].count()==expected else np.nan
        rows.append(row)
    return pd.DataFrame(rows)

def pentads(f,year):
    """Vectorized equivalent of the explicitly retained reference implementation."""
    f=f.copy();f['pentad']=np.minimum((pd.to_datetime(f.date).dt.dayofyear-1)//5+1,73)
    grouped=f.groupby(['grid_id','pentad'],sort=True)
    stats=grouped[BANDS+DERIVED].agg(['mean','count'])
    keys=stats.index.to_frame(index=False)
    expected=np.where(keys.pentad.to_numpy()==73,(dt.date(year+1,1,1)-dt.date(year,1,1)).days-360,5)
    actual=grouped.date.nunique().to_numpy()
    starts=pd.Timestamp(year,1,1)+pd.to_timedelta((keys.pentad.to_numpy()-1)*5,unit='D')
    result=keys[['grid_id']].copy();result['date']=starts.strftime('%Y-%m-%d');result['period_start']=result.date
    result['period_end']=(starts+pd.to_timedelta(expected-1,unit='D')).strftime('%Y-%m-%d')
    result['period_days']=expected;result['pentad']=keys.pentad.astype('int64');result['observed_calendar_days']=actual;result['calendar_complete']=actual==expected
    for col in BANDS+DERIVED:
        counts=stats[(col,'count')].to_numpy();result[col+'_valid_days']=counts
        result[col+'_mean']=np.where((counts==expected)&(actual==expected),stats[(col,'mean')].to_numpy(),np.nan)
    sums=grouped[['precipitation_mm','solar_radiation_mj']].sum()
    for col in sums:
        result[col+'_sum']=np.where((stats[(col,'count')].to_numpy()==expected)&(actual==expected),sums[col].to_numpy(),np.nan)
    return result

def budget():
    used=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file())
    inventory=json.loads((META/'server_migration/inventory.json').read_text())
    local_preserved=inventory['bytes']+inventory['excluded_legacy_bytes']
    if used+local_preserved+2*1024**3>250*1024**3:raise RuntimeError('250 GiB total storage budget including preserved local copy would be exceeded')
    if shutil.disk_usage(ROOT).free<42*1024**3:raise RuntimeError('40 GiB free-space reserve plus request headroom')
    return {'server_project_bytes':used,'preserved_local_bytes':local_preserved}

def write_partition(frame,path,proof,identity,provenance):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
    save_json(proof,{'identity':identity,'rows':len(frame),'output_path':str(path.relative_to(ROOT)),
                     'output_sha256':hash_file(path),'output_bytes':path.stat().st_size,'provenance':provenance})

def verified(path,proof,identity):
    if not proof.exists():return False
    old=json.loads(proof.read_text())
    if old['identity']!=identity:raise ValueError('Climate processing identity changed; explicit revision required')
    if path.exists() and hash_file(path)==old['output_sha256']:return True
    raise ValueError('Climate checkpoint checksum mismatch; retain for inspection')

def main():
    if os.name=='nt':raise RuntimeError('National processing runs on the server')
    common.CFG.update(yaml.safe_load((ROOT/'configs/server_runtime.yaml').read_text()))
    common.HTTP_SESSION.trust_env=False
    STATE.mkdir(parents=True,exist_ok=True)
    owned_block=os.environ.get('FOREST_CLIMATE_BLOCK')
    with process_lock(STATE/(('.writer-'+owned_block+'.lock') if owned_block else '.writer.lock'),timeout=1):
        initialize();ee.data.setDefaultWorkloadTag('forest-stage1c-national')
        registry_path=META/'final_dataset_v1/spatial_grid_registry.parquet'
        grids=pd.read_parquet(registry_path)
        grids['block_row']=grids.grid_row//64;grids['block_col']=grids.grid_col//64
        blocks=list(grids.groupby(['block_row','block_col'],sort=True))
        if owned_block:blocks=[(key,g) for key,g in blocks if f'r{key[0]:02d}_c{key[1]:02d}'==owned_block]
        if not blocks:raise ValueError('Climate worker owns no frozen spatial block')
        implementation=hash_file(__file__)
        compatibility=json.loads((STATE/'implementation_compatibility.json').read_text())
        if compatibility['status']!='PASS' or compatibility['implementation_sha256']!=implementation or compatibility['scientific_revision']!=SCIENTIFIC_REVISION:
            raise ValueError('Unreviewed climate implementation revision')
        code=SCIENTIFIC_REVISION;domain_sha=hash_file(registry_path)
        plan={'selected_grids':len(grids),'expected_daily_rows':len(grids)*14610,'years':[1981,2020],
              'national_spatial_blocks':len(blocks),'max_grid_window':[64,64],'maximum_bands':896,
              'maximum_uncompressed_response_bytes':64*64*128*7*8,'gee_concurrency':1,'core_variables':BANDS,
              'vpd_formula_source':'https://www.fao.org/4/x0490e/x0490e07.htm',
              'vpd_caveat':'FAO saturation vapor pressure at daily mean temperature minus saturation at daily mean dewpoint; nonlinear daily-mean approximation, not subdaily VPD average; negatives retained and flagged by audit',
              'pentad_rule':'73 per year; final period 5 days in common year, 6 days in leap year; no means across missing days',
              'grid_registry_sha256':domain_sha,'scientific_revision':code,'implementation_sha256':implementation,'budget':budget()}
        save_json(STATE/('worker_plans/'+owned_block+'.json' if owned_block else 'national_plan.json'),plan)
        failures=0;completed=0
        for year in range(1981,2021):
            collection=ee.ImageCollection(common.REGISTRY['D2']['collection']).filterDate(f'{year}-01-01',f'{year+1}-01-01').sort('system:time_start').select(BANDS)
            calendar_path=STATE/'source_calendar'/f'{year}.json'
            with process_lock(calendar_path.with_suffix('.lock')):
                if calendar_path.exists():info=json.loads(calendar_path.read_text())
                else:
                    info=ee.Dictionary({'dates':collection.aggregate_array('system:time_start'),'projection':collection.first().select(BANDS[0]).projection()}).getInfo()
                    save_json(calendar_path,info)
            dates=pd.to_datetime(info['dates'],unit='ms').strftime('%Y-%m-%d').tolist()
            if dates!=pd.date_range(f'{year}-01-01',f'{year}-12-31').strftime('%Y-%m-%d').tolist():raise ValueError('Source calendar incomplete')
            if info['projection']['crs']!='EPSG:4326' or not np.allclose(info['projection']['transform'],list(ERA)[:6],rtol=0,atol=1e-10):raise ValueError('Native ERA5 grid changed')
            legacy_paths=list((ROOT/'data/processed/stage1b/era5_daily'/f'year={year}').glob('*.parquet'))
            legacy=pd.concat([pd.read_parquet(p) for p in legacy_paths],ignore_index=True)
            legacy_ids=set(legacy.grid_id);legacy_proof={str(p.relative_to(ROOT)):hash_file(p) for p in legacy_paths}
            if legacy.duplicated(['grid_id','date']).any():raise ValueError('Duplicate legacy climate keys')
            for (br,bc),group in blocks:
                block=f'r{br:02d}_c{bc:02d}';r0=int(group.grid_row.min());c0=int(group.grid_col.min())
                h=int(group.grid_row.max()-r0+1);w=int(group.grid_col.max()-c0+1)
                local=ERA*Affine.translation(c0,r0);gids=group.grid_id.to_numpy()
                fresh=group[~group.grid_id.isin(legacy_ids)]
                reuse=legacy[legacy.grid_id.isin(set(gids))]
                # Do not fetch already verified legacy values again. Mask those
                # native cells before download; substitute the immutable table.
                source=collection
                if len(reuse):
                    coords=ee.Image.pixelCoordinates(ee.Projection('EPSG:4326',list(ERA)[:6]))
                    mask=ee.Image.constant(1)
                    for old in group[group.grid_id.isin(legacy_ids)].itertuples():
                        mask=mask.where(coords.select('x').eq(int(old.grid_col)).And(coords.select('y').eq(int(old.grid_row))),0)
                    source=source.map(lambda image:image.updateMask(mask))
                chunk_paths=[]
                for offset in range(0,len(dates),128):
                    if (STATE/'stop_at_checkpoint.request').exists():return
                    ds=dates[offset:offset+128];label=f'{year}_{block}_{offset:03d}'
                    path=BASE/'climate_daily'/f'year={year}'/f'block={block}'/f'part-{offset:03d}.parquet'
                    proof=STATE/(label+'.json')
                    ident=hashlib.sha256(json.dumps({'code':code,'grid':domain_sha,'year':year,'block':block,'dates':ds,'legacy':legacy_proof},sort_keys=True).encode()).hexdigest()
                    if verified(path,proof,ident):chunk_paths.append(path);continue
                    try:
                        if completed%12==0:budget()
                        provenance={'collection':common.REGISTRY['D2']['collection'],'bands':BANDS,'dates':ds,'native_affine':list(local)[:6],
                          'implementation_sha256':implementation,'scientific_revision':SCIENTIFIC_REVISION,
                          'grid_version':GRID_VERSION,'source_projection':info['projection'],'legacy_partitions':legacy_proof,
                          'legacy_reused_grid_count':reuse.grid_id.nunique(),'source_mask_preserved':True,'actual_eecu':'UNKNOWN: not exposed by synchronous API'}
                        pieces=[]
                        if len(fresh):
                            end=str(pd.Timestamp(ds[-1])+pd.Timedelta(days=1))[:10]
                            image=source.filterDate(ds[0],end).toBands().toDouble().unmask(-9999,False)
                            payload=download_native(image,{'name':'era5_'+label,'crs':'EPSG:4326','crs_transform':list(local)[:6],'dimensions':[w,h],'format':'GEO_TIFF'},wait_for_pause=True)
                            with MemoryFile(payload) as memory:
                                with memory.open() as raster:
                                    if raster.shape!=(h,w) or raster.count!=len(ds)*7 or not np.allclose(list(raster.transform)[:6],list(local)[:6],rtol=0,atol=1e-8):raise ValueError('Native export changed')
                                    a=raster.read().reshape(len(ds),7,h,w)
                            values=a[:,:,fresh.grid_row.to_numpy()-r0,fresh.grid_col.to_numpy()-c0].transpose(0,2,1).reshape(-1,7)
                            values=np.where(values==-9999,np.nan,values)
                            new=pd.DataFrame(values,columns=BANDS);new['grid_id']=np.tile(fresh.grid_id.to_numpy(),len(ds));new['date']=np.repeat(ds,len(fresh))
                            new['source_reuse']='server_GEE_native_download';pieces.append(new)
                            provenance.update(export_sha256=hashlib.sha256(payload).hexdigest(),network_payload_bytes=len(payload),dtype='float64')
                        if len(reuse):
                            old=reuse[reuse.date.isin(ds)][['grid_id','date']+BANDS].copy();old['source_reuse']='verified_stage1b_partition';pieces.append(old)
                        f=derive(pd.concat(pieces,ignore_index=True))
                        if len(f)!=len(group)*len(ds) or f.duplicated(['grid_id','date']).any():raise ValueError('Climate output calendar mismatch')
                        write_partition(f,path,proof,ident,provenance);chunk_paths.append(path)
                        completed+=1;failures=0
                        save_json(STATE/('worker_progress/'+owned_block+'.json' if owned_block else 'progress.json'),{'last_verified':label,'completed_new_chunks_this_run':completed,'expected_daily_rows':plan['expected_daily_rows'],'status':'RUNNING'})
                        print('CLIMATE_VERIFIED',label,len(f),'rows',provenance.get('network_payload_bytes',0),'bytes',flush=True)
                    except Exception as exc:
                        failures+=1;save_json(STATE/(label+'.failure.json'),{'error':safe_error(exc),'exception_type':type(exc).__name__,'processing_complete':False})
                        print('CLIMATE_BLOCKED',label,type(exc).__name__,flush=True)
                        if failures>=3:raise RuntimeError('Three consecutive climate failures; checkpoints retained') from None
                        break
                if len(chunk_paths)==3:
                    hydro=BASE/'hydrology_pentad'/f'year={year}'/(block+'.parquet');proof=STATE/f'pentad_{year}_{block}.json'
                    ident=hashlib.sha256(json.dumps({'code':code,'inputs':{str(p.relative_to(ROOT)):hash_file(p) for p in chunk_paths}},sort_keys=True).encode()).hexdigest()
                    if not verified(hydro,proof,ident):
                        daily=pd.concat([pd.read_parquet(p) for p in chunk_paths],ignore_index=True);pentad=pentads(daily,year)
                        if len(pentad)!=len(group)*73 or not pentad.calendar_complete.all():raise ValueError('Pentad source calendar incomplete')
                        write_partition(pentad,hydro,proof,ident,{'daily_partitions':[str(p.relative_to(ROOT)) for p in chunk_paths],'period_rule':plan['pentad_rule']})
        complete_path=STATE/('completed_spatial_blocks/'+owned_block+'.json' if owned_block else 'processing_calendar_complete.json')
        if owned_block:
            for year in range(1981,2021):
                for offset in [0,128,256]:
                    if not (STATE/f'{year}_{owned_block}_{offset:03d}.json').exists():raise ValueError('Climate worker calendar remains incomplete')
                if not (STATE/f'pentad_{year}_{owned_block}.json').exists():raise ValueError('Hydrology worker calendar remains incomplete')
        save_json(complete_path,{'status':'PROCESSING_FINISHED_PENDING_NATIONAL_AUDIT','expected_daily_rows':plan['expected_daily_rows'],'owned_block':owned_block})

if __name__=='__main__':main()
