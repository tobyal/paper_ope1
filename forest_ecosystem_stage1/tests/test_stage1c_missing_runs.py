import sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from stage1c_quality_audit import continuous_runs

def test_missing_run_crosses_year_but_not_unprocessed_or_identity_break():
    # Last 5-day acquisition period of one year followed by next year's 8 days.
    mask=np.array([[0,1,1,0,1],[1,1,0,1,1]],bool)
    lengths,days,hist=continuous_runs(mask,np.array([8,5,8,8,8]),np.array(['natural','planted']))
    assert lengths.tolist()==[2,2] and days.tolist()==[13,16]
    assert sum(r['run_count'] for r in hist)==4
    assert next(r['run_count'] for r in hist if r['forest_type']=='planted' and r['run_length_periods']==2)==2
