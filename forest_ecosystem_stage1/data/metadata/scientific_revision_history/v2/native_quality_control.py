"""Collection-specific official bit definitions and explicit strict policy."""
import datetime as dt
import numpy as np,yaml
from common import ROOT,hash_file
CONFIG_PATH=ROOT/'configs/stage1b_processing.yaml'
CONFIG=yaml.safe_load(CONFIG_PATH.read_text())
QC_VERSION=CONFIG['version'];QC_SHA=hash_file(CONFIG_PATH)

def period(item):
    p=item['properties'];start=dt.date.fromisoformat(p['start_datetime'][:10]);end=dt.date.fromisoformat(p['end_datetime'][:10])
    expected=min(start+dt.timedelta(days=7),dt.date(start.year,12,31))
    # PC catalog uses a nominal eight-day ending for some last-of-year items.
    # MODIS actual composites end on Dec 31 (5/6 days). Keep catalog dates in
    # provenance and derive the actual calendar period, never invent extra days.
    if end not in [expected,start+dt.timedelta(days=7)] or (start.timetuple().tm_yday-1)%8:raise ValueError('Unexpected native composite period')
    return start,expected,(expected-start).days+1

def bits(a,start,width=1):return (a.astype(np.uint32)>>start)&((1<<width)-1)

def evi(raw,start,end):
    red,nir,blue=[raw['sur_refl_b0'+str(i)].astype(np.float64) for i in [1,2,3]]
    q=raw['sur_refl_qc_500m'];s=raw['sur_refl_state_500m'];d=raw['sur_refl_day_of_year']
    valid_range=np.logical_and.reduce([(x>=-100)&(x<=16000) for x in [red,nir,blue]])
    qa=(q!=4294967295)&(s!=65535)&(bits(q,0,2)==0)&(bits(q,2,4)==0)&(bits(q,6,4)==0)&(bits(q,10,4)==0)&(bits(q,30)==1)
    qa&=(bits(s,0,2)==0)&(bits(s,2)==0)&(bits(s,3,3)==1)&(bits(s,6,2)!=3)&(bits(s,8,2)==0)&(bits(s,10)==0)&(bits(s,12)==0)&(bits(s,13)==0)&(bits(s,15)==0)
    doy_valid=(d>=start.timetuple().tm_yday)&(d<=end.timetuple().tm_yday)
    red*=.0001;nir*=.0001;blue*=.0001
    den=nir+6*red-7.5*blue+1
    numerical=np.isfinite(den)&(np.abs(den)>CONFIG['evi_denominator_absolute_tolerance'])
    valid=valid_range&qa&doy_valid&numerical
    result=np.full(red.shape,np.nan);np.divide(2.5*(nir-red),den,out=result,where=valid)
    valid&=np.isfinite(result);result[~valid]=np.nan
    return result,valid,dict(total_pixels=int(red.size),range_rejected=int((~valid_range).sum()),qa_rejected=int((~qa).sum()),doy_rejected=int((~doy_valid).sum()),denominator_rejected=int((~numerical).sum()),valid_pixels=int(valid.sum()),unclipped_outside_minus1_plus1=int((valid&((result < -1)|(result>1))).sum()))

def gpp(raw):
    a=raw['Gpp_500m'];q=raw['Psn_QC_500m']
    valid_range=(a>=0)&(a<=30000)
    qa=(q!=255)&(bits(q,0)==0)&(bits(q,1)==0)&(bits(q,2)==0)&(bits(q,3,2)==0)&(bits(q,5,3)<=1)
    valid=valid_range&qa;result=np.where(valid,a.astype(np.float64)*.0001,np.nan)
    return result,valid,dict(total_pixels=int(a.size),range_rejected=int((~valid_range).sum()),qa_rejected=int((~qa).sum()),valid_pixels=int(valid.sum()))
