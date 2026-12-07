import json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import pandas as pd
from stage1c_throttle import read_events,control
rows=read_events(time.time()-180)
if rows:
    frame=pd.DataFrame(rows)
    print(frame.groupby(['service','operation','endpoint','status']).agg(attempts=('ok','size'),successes=('ok','sum'),mean_seconds=('elapsed','mean')).to_string())
print(json.dumps({k:v for k,v in control().items() if k in ['gee','pc','cpu','gee_rps','pc_rps','last_reduction']},indent=2))
