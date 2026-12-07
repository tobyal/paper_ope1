"""Reuse all three SIF NetCDF files, apply original scales once, match by area."""
import datetime as dt,hashlib,json,os
from pathlib import Path
import netCDF4,numpy as np,pandas as pd
from pyproj import Transformer
from shapely.ops import transform as transform_geometry
from shapely.geometry import box
from affine import Affine
from common import ROOT,RAW,META,REPORT,hash_file,save_json,process_lock
from forest_spatial_index import ERA,rectangle_poly,cvp_crs

BASE=ROOT/'data/processed/final_research_dataset_v1'
STATE=BASE/'quality_control/sif';YEARS=[2018,2019,2020]

def edges(centers):
    centers=np.asarray(centers,dtype=float)
    return np.r_[centers[0]-(centers[1]-centers[0])/2,(centers[:-1]+centers[1:])/2,centers[-1]+(centers[-1]-centers[-2])/2]

def weights(grids,lat,lon):
    le=edges(lon);ae=edges(lat);tr=Transformer.from_crs('EPSG:4326',cvp_crs(),always_xy=True)
    rows=[];errors=[]
    for i,g in enumerate(grids.itertuples()):
        left,top=ERA*(g.grid_col,g.grid_row);right,bottom=ERA*(g.grid_col+1,g.grid_row+1)
        rr=np.arange(max(0,np.searchsorted(ae,bottom,side='right')-1),min(len(lat),np.searchsorted(ae,top,side='left')))
        cc=np.arange(max(0,np.searchsorted(le,left,side='right')-1),min(len(lon),np.searchsorted(le,right,side='left')))
        total=0
        for r in rr:
            for c in cc:
                x0=max(left,le[c]);x1=min(right,le[c+1]);y0=max(bottom,ae[r]);y1=min(top,ae[r+1])
                if x1<=x0 or y1<=y0:continue
                af=Affine(x1-x0,0,x0,0,y0-y1,y1)
                p=transform_geometry(tr.transform,rectangle_poly(af,0,0,n=8));area=p.area
                if area<=1e-6:continue
                native_af=Affine(le[c+1]-le[c],0,le[c],0,ae[r]-ae[r+1],ae[r+1])
                native_area=transform_geometry(tr.transform,rectangle_poly(native_af,0,0,n=8)).area
                rows.append((i,int(r),int(c),area,native_area));total+=area
        errors.append(abs(total-g.total_grid_area)/g.total_grid_area)
    if max(errors)>1e-6:raise ValueError('SIF grid matching area conservation failed')
    return pd.DataFrame(rows,columns=['target_index','source_row','source_col','area_m2','source_cell_area_m2']),max(errors)

def main():
    if os.name=='nt':raise RuntimeError('National processing runs on the server')
    STATE.mkdir(parents=True,exist_ok=True)
    with process_lock(STATE/'.writer.lock',timeout=1):
        registry=META/'final_dataset_v1/spatial_grid_registry.parquet';grids=pd.read_parquet(registry).sort_values('grid_id').reset_index(drop=True)
        attrs=pd.concat([pd.read_parquet(p,filters=[('forest_map_year','==',2015)]) for p in (BASE/'forest_grid_attributes').glob('block=*/part.parquet')],ignore_index=True).set_index('grid_id').reindex(grids.grid_id)
        specrows=[];files=[];calendar_rows=[];code=hash_file(__file__)
        for year in YEARS:
            path=next((RAW/'tropomi_sif').glob(f'*{year}.nc'))
            source_proof=json.loads(path.with_suffix('.nc.verified.json').read_text())
            if hash_file(path)!=source_proof['sha256']:raise ValueError('SIF source SHA mismatch')
            with netCDF4.Dataset(path) as src:
                lat=np.asarray(src['lat'][:],float);lon=np.asarray(src['lon'][:],float);tv=src['time']
                dates=[dt.date(x.year,x.month,x.day) for x in netCDF4.num2date(tv[:],tv.units)]
                if year==2018 and (len(dates)!=31 or str(dates[0])!='2018-05-01'):raise ValueError('Unexpected 2018 source range')
                if year!=2018 and len(dates)!=46:raise ValueError('Unexpected source time count')
                wp=STATE/'native_area_weights.parquet';pr=STATE/'native_area_weights.json'
                coordsha=hashlib.sha256(lat.tobytes()+lon.tobytes()).hexdigest()
                if wp.exists():
                    w=pd.read_parquet(wp);proof=json.loads(pr.read_text())
                    if proof['coordinate_sha256']!=coordsha or proof['grid_registry_sha256']!=hash_file(registry) or proof['weights_sha256']!=hash_file(wp):raise ValueError('SIF grid identity changed')
                else:
                    w,error=weights(grids,lat,lon);w.to_parquet(wp,index=False,compression='zstd')
                    save_json(pr,{'coordinate_sha256':coordsha,'grid_registry_sha256':hash_file(registry),'weights_sha256':hash_file(wp),
                                  'maximum_relative_area_discrepancy':error,'method':'actual coordinate midpoint edges; densified geographic intersection rectangles in CVP equal-area CRS; float32 coordinate roundoff preserved'})
                r0=int(w.source_row.min());r1=int(w.source_row.max());c0=int(w.source_col.min());c1=int(w.source_col.max())
                rr=w.source_row.to_numpy()-r0;cc=w.source_col.to_numpy()-c0;idx=w.target_index.to_numpy();area=w.area_m2.to_numpy();n_grid=len(grids)
                variables={};spec={}
                for key in ['sif_dc','cloud_fraction','n','sif_dc_std','cloud_fraction_std']:
                    if key not in src.variables:continue
                    v=src[key];v.set_auto_maskandscale(False);a=np.asarray(v[r0:r1+1,c0:c1+1,:])
                    variables[key]=a[rr,cc,:]
                    spec[key]={'scale_factor':float(getattr(v,'scale_factor',1)),'add_offset':float(getattr(v,'add_offset',0)),
                               'fill_value':float(v._FillValue),'units':getattr(v,'units',None),'description':getattr(v,'description',None)}
                specrows.append({'year':year,'source_sha256':source_proof['sha256'],'variables':spec})
                for ti,start in enumerate(dates):
                    label=str(start);dest=BASE/'sif_validation'/f'year={year}'/(label+'.parquet');receipt=STATE/(label+'.json')
                    identity=hashlib.sha256((code+source_proof['sha256']+hash_file(registry)+label).encode()).hexdigest()
                    if receipt.exists():
                        proof=json.loads(receipt.read_text())
                        if proof['identity']!=identity or hash_file(dest)!=proof['sha256']:raise ValueError('SIF output checkpoint changed')
                        files.append(proof);continue
                    nominal_end=start+dt.timedelta(days=7);analysis_end=min(nominal_end,dt.date(year,12,31))
                    f=grids[['grid_id','longitude','latitude','total_grid_area']].copy();f['date']=label;f['period_start']=label
                    f['period_end']=str(analysis_end);f['source_nominal_period_end']=str(nominal_end);f['source_nominal_period_days']=8
                    f['analysis_period_days']=(analysis_end-start).days+1
                    f['year_end_source_bound_not_explicit']=nominal_end.year!=year
                    f['temporal_support_status']='nominal 8-day from source starts; annual end clipping is an analysis boundary, not verified source end'
                    f['eligible_within_2020_without_future_support_assumption']=not(year==2020 and nominal_end.year>2020)
                    f['forest_map_year']=2015;f['forest_map_age_years']=year-2015
                    for col in ['mapped_forest_fraction','natural_share_of_mapped_forest','planted_share_of_mapped_forest']:
                        f[col]=attrs[col].to_numpy()
                    f['forest_specific_observation']=False
                    for key,raw in variables.items():
                        x=raw[:,ti].astype(float);s=spec[key];valid=np.isfinite(x)&(x!=s['fill_value'])
                        x=x*s['scale_factor']+s['add_offset']
                        if key=='sif_dc':
                            n=variables['n'][:,ti];valid&=np.isfinite(n)&(n>0)&(n!=spec['n']['fill_value'])
                        a=np.bincount(idx,weights=np.where(valid,area,0),minlength=n_grid)
                        sx=np.bincount(idx,weights=np.where(valid,area*x,0),minlength=n_grid)
                        sx2=np.bincount(idx,weights=np.where(valid,area*x*x,0),minlength=n_grid)
                        mean=np.divide(sx,a,out=np.full(n_grid,np.nan),where=a>0)
                        second=np.divide(sx2,a,out=np.full(n_grid,np.nan),where=a>0)
                        f[key+'_area_weighted_mean']=mean;f[key+'_between_native_cell_std']=np.sqrt(np.maximum(0,second-mean*mean))
                        f[key+'_valid_area_m2']=a;f[key+'_valid_area_fraction']=a/grids.total_grid_area.to_numpy()
                        f[key+'_contributing_native_cells']=np.bincount(idx,weights=valid.astype(int),minlength=n_grid).astype(int)
                        if key=='n':f['observation_count_area_allocated']=np.bincount(idx,weights=np.where(valid,x*area/w.source_cell_area_m2.to_numpy(),0),minlength=n_grid)
                    f['sif_units']=spec['sif_dc']['units'];f['source_file']=path.name;f['source_sha256']=source_proof['sha256']
                    f['ecological_period_start']=label;f['gpp_period_overlap_days']=(analysis_end-start).days+1
                    dest.parent.mkdir(parents=True,exist_ok=True);tmp=dest.with_suffix('.parquet.part');f.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,dest)
                    proof={'identity':identity,'date':label,'rows':len(f),'sha256':hash_file(dest),'output_path':str(dest.relative_to(ROOT)),
                           'source_sha256':source_proof['sha256'],'source_file':path.name,'network_payload_bytes':0,'scale_applied_once':True}
                    save_json(receipt,proof);files.append(proof)
                    print('SIF_VERIFIED',label,len(f),flush=True)
        save_json(META/'final_dataset_v1/D10_processing_semantics.json',{'source_variables':specrows,'files':files,
          'source_units_conflict':'NetCDF sif_dc description says Instantaneous SIF at 740 nm; publisher record defines dcSIF as day-length corrected daily-average SIF. Preserve both annotations.',
          'year_end_limitation':'No explicit time bounds supplied. Nominal 8-day end retained; analysis boundary clipped to calendar year without claiming raw source exclusion. Final 2020 composite is not eligible for strict no-future-support analysis until resolved.',
          '2018_january_april':'SOURCE_NOT_OBSERVED; not processed zeros','forest_specific_interpretation':False,
          'n_semantics':'source n is oversampling average pixel count; area-allocated count may be fractional and is not an independent forest-specific observation count',
          'total_rows':sum(f['rows'] for f in files),'expected_rows':len(grids)*123,'processing_calendar_complete':len(files)==123})
        print('SIF_NATIONAL_CALENDAR_COMPLETE',len(files),flush=True)

if __name__=='__main__':main()
