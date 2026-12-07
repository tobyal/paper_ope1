"""Permit a compatible implementation revision only after actual output comparison."""
import hashlib,json,sys,time
from pathlib import Path
import numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts/data_acquisition'))
from stage1c_climate import BASE,STATE,SCIENTIFIC_REVISION,pentads,pentads_reference,derive,BANDS

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    reference=ROOT/'data/metadata/server_migration/code_history/stage1c_climate_initial.py'
    if sha(reference)!=SCIENTIFIC_REVISION:raise ValueError('Original implementation archive changed')
    proofs=[]
    for old in sorted((BASE/'hydrology_pentad/year=1981').glob('*.parquet')):
        files=list((BASE/'climate_daily/year=1981'/('block='+old.stem)).glob('*.parquet'))
        daily=pd.concat([pd.read_parquet(p) for p in files],ignore_index=True)
        start=time.monotonic();fast=pentads(daily,1981);elapsed=time.monotonic()-start
        prior=pd.read_parquet(old)
        pd.testing.assert_frame_equal(fast,prior,check_exact=False,rtol=1e-13,atol=1e-10)
        proofs.append({'original_output':str(old.relative_to(ROOT)),'original_sha256':sha(old),'daily_rows':len(daily),'pentad_rows':len(fast),'vectorized_seconds':elapsed})
    if len(proofs)<2:raise ValueError('Not enough existing real annual partitions for equivalence check')
    dates=pd.date_range('2020-12-26','2020-12-31').strftime('%Y-%m-%d')
    frame=derive(pd.DataFrame({'grid_id':'boundary','date':dates,**{b:np.ones(6) for b in BANDS}}));frame.loc[2,'rootzone_soil_moisture']=np.nan
    for case in [frame,frame.drop(index=0)]:pd.testing.assert_frame_equal(pentads(case,2020),pentads_reference(case,2020),check_exact=False,rtol=1e-13,atol=1e-10)
    result={'status':'PASS','scientific_revision':SCIENTIFIC_REVISION,'implementation_sha256':sha(ROOT/'scripts/data_acquisition/stage1c_climate.py'),
      'reason':'Vectorized pandas group statistics, same calendar/missing/units semantics. Existing scientific checkpoint identity retained explicitly; current implementation SHA recorded separately.',
      'actual_partition_equivalence':proofs,'boundary_cases':['leap-year six-day final pentad','missing source value','missing calendar day'],
      'raw_data_redownloaded':False,'prior_output_modified':False,'atol':1e-10,'rtol':1e-13}
    (STATE/'implementation_compatibility.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)

if __name__=='__main__':main()
