"""Read existing SIF files only, preserving native cells, raw scales and missingness."""
import json
import numpy as np,pandas as pd,netCDF4
from common import *
from forest_spatial_index import OUT

def run():
    regions=json.loads((META/'pilot_regions.json').read_text())['regions'];records=[]
    for path in sorted((RAW/'tropomi_sif').glob('*.nc')):
        proof=json.loads(path.with_suffix('.nc.verified.json').read_text());year=int(path.stem[-4:])
        with netCDF4.Dataset(path) as src:
            lat=np.asarray(src['lat'][:]);lon=np.asarray(src['lon'][:]);tv=src['time'];dates=[str(x)[:10] for x in netCDF4.num2date(tv[:],tv.units)]
            if year==2018 and dates[0]!='2018-05-01':raise ValueError('Unexpected original SIF starting date')
            if not set(['sif_dc','cloud_fraction','n'])<=set(src.variables):raise ValueError('Required SIF variables absent')
            specs={k:dict(dtype=str(src[k].dtype),scale_factor=float(getattr(src[k],'scale_factor',1)),add_offset=float(getattr(src[k],'add_offset',0)),fill_value=float(src[k]._FillValue),units=getattr(src[k],'units',None)) for k in ['sif_dc','sif_dc_std','cloud_fraction','cloud_fraction_std','n'] if k in src.variables}
            for region in regions:
                w,s,e,n=region['bbox'];rr=np.flatnonzero((lat>=s)&(lat<n));cc=np.flatnonzero((lon>=w)&(lon<e));data={}
                for key in specs:
                    src[key].set_auto_maskandscale(False);a=np.asarray(src[key][slice(rr.min(),rr.max()+1),slice(cc.min(),cc.max()+1),:]);data[key]=a
                rows=[]
                for i,r in enumerate(rr):
                    for j,c in enumerate(cc):
                        for t,date in enumerate(dates):
                            row=dict(source_grid_id=f'sif_r{r:04d}_c{c:04d}',source_row=int(r),source_col=int(c),longitude=float(lon[c]),latitude=float(lat[r]),date=date,source_filename=path.name)
                            for key,a in data.items():row[key+'_raw']=float(a[i,j,t]) if np.isfinite(a[i,j,t]) and a[i,j,t]!=specs[key]['fill_value'] else None
                            rows.append(row)
                frame=pd.DataFrame(rows);dest=OUT/'sif_native'/f'year={year}'/f'{region["region_id"]}.parquet';dest.parent.mkdir(parents=True,exist_ok=True);frame.to_parquet(dest,index=False,compression='zstd')
                records.append(dict(dataset='D10',region=region['region_id'],year=year,path=str(dest),rows=len(frame),native_time_steps=len(dates),first_date=dates[0],last_date=dates[-1],source_path=str(path),source_sha256=proof['sha256'],source_variable_semantics=specs,output_sha256=hash_file(dest),actual_bytes=dest.stat().st_size,network_payload_bytes=0,source_files_reused=True,forest_specific_interpretation=False,scales_not_yet_applied=True,source_mask_preserved_as_null=True))
    save_json(META/'D10_pilot_structured_provenance.json',records);pd.DataFrame([{k:v for k,v in x.items() if k!='source_variable_semantics'} for x in records]).to_csv(REPORT/'D10_pilot_native_coverage.csv',index=False);log('SIF_PILOT_EXTRACTED',partitions=len(records),network_bytes=0,original_files_preserved=True)

if __name__=='__main__':run()
