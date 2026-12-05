"""Inspect real SIF time/support/missingness; no scaling output, resampling or inference."""
import json,calendar
import numpy as np,pandas as pd,netCDF4
from common import *

def run():
    records=[]
    for p in sorted((RAW/'tropomi_sif').glob('*.nc')):
        proof=verified(p)
        if not proof:continue
        with netCDF4.Dataset(p) as src:
            lat=np.asarray(src['lat'][:]);lon=np.asarray(src['lon'][:]);t=src['time'];times=netCDF4.num2date(t[:],t.units);dates=pd.DatetimeIndex([str(x)[:10] for x in times])
            if len(dates)!=len(set(dates)) or not np.all(np.diff(dates.values).astype('timedelta64[D]').astype(int)==8):raise ValueError('Duplicated or non-eight-day native SIF time axis')
            w,s,e,n=CFG['discovery_bbox'];ys=np.flatnonzero((lat>=s)&(lat<=n));xs=np.flatnonzero((lon>=w)&(lon<=e));window=(slice(ys.min(),ys.max()+1),slice(xs.min(),xs.max()+1),slice(None));values={}
            for name in ['sif_dc','cloud_fraction','n']:
                v=src[name];v.set_auto_maskandscale(False);a=np.asarray(v[window]);good=np.isfinite(a)&(a!=v._FillValue)
                values[name+'_valid']=good.sum(axis=(0,1)).tolist()
                if name=='sif_dc':values['sif_negative_raw_retained']=((a<0)&good).sum(axis=(0,1)).tolist()
                if name=='n':values['n_nonpositive_nonfill']=((a<=0)&good).sum(axis=(0,1)).tolist()
            for i,date in enumerate(dates):records.append({'filename':p.name,'year':date.year,'interval_start':str(date.date()),'interval_end_exclusive':str(min(date+pd.Timedelta(days=8),pd.Timestamp(f'{date.year+1}-01-01')).date()),'native_envelope_pixels':len(ys)*len(xs),**{k:v[i] for k,v in values.items()},'region_support':'China discovery rectangle, not a forest mask','no_quality_threshold_applied':True})
    pd.DataFrame(records).to_csv(REPORT/'sif_native_coverage.csv',index=False)
    if records:
        save_json(REPORT/'sif_native_coverage_summary.json',{'status':'SAMPLE_VERIFIED','annual_files':len(set(x['filename'] for x in records)),'native_time_steps':len(records),'discovery_bbox':CFG['discovery_bbox'],'actual_first_interval':records[0]['interval_start'],'actual_last_interval_start':records[-1]['interval_start'],'no_invented_january_to_april_2018':True,'reconstruction_or_ecological_analysis':False})
    log('SIF_NATIVE_COVERAGE_CHECKED',files=len(set(x['filename'] for x in records)),time_steps=len(records))

if __name__=='__main__':run()
