"""Verify numerical functions and retained payloads before adaptive resumption."""
import ast,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import numpy as np,pandas as pd
from common import ROOT,META,REPORT,save_json,hash_file
from stage1c_climate import derive,pentads,pentads_reference,BANDS,DERIVED,STATE,SCIENTIFIC_REVISION,BASE

def functions(path):
    return {node.name:ast.dump(node,include_attributes=False) for node in ast.parse(path.read_text()).body if isinstance(node,ast.FunctionDef)}

def main():
    old=META/'server_migration/code_history/pre_adaptive';checks=[]
    for file,excluded in [('stage1c_climate.py',{'main'}),('stage1c_modis.py',{'main'}),('stage1c_auxiliary.py',{'run'}),('stage1c_landcover.py',{'main'}),('stage1c_static_aggregate.py',{'main'})]:
        before=functions(old/file);after=functions(ROOT/'scripts/data_acquisition'/file)
        names=[name for name in before if name not in excluded]
        if any(before[name]!=after[name] for name in names):raise ValueError('Scientific function changed: '+file)
        checks.append({'file':file,'scientific_functions_AST_identical':names})
    retained=[]
    for receipt in sorted(STATE.glob('*.json')):
        record=json.loads(receipt.read_text())
        if 'output_path' not in record:continue
        path=ROOT/record['output_path']
        if hash_file(path)!=record['output_sha256']:raise ValueError('Existing climate checkpoint changed')
        retained.append({'identity':record['identity'],'sha256':record['output_sha256'],'path':record['output_path']})
    # Real production values: derive and pentads must retain the exact fields,
    # null masks and original calendar semantics after scheduling changes.
    files=sorted((BASE/'climate_daily/year=1981').rglob('*.parquet'));sample=pd.concat([pd.read_parquet(p) for p in files[:3]],ignore_index=True)
    ids=sample.grid_id.unique()[:3];sample=sample[sample.grid_id.isin(ids)];new=derive(sample[['grid_id','date']+BANDS])
    for col in DERIVED:
        if not np.allclose(sample[col],new[col],rtol=0,atol=0,equal_nan=True):raise ValueError('Real derived climate data changed')
    a=pentads(sample,1981).sort_values(['grid_id','date']).reset_index(drop=True);b=pentads_reference(sample,1981).sort_values(['grid_id','date']).reset_index(drop=True)
    for col in a:
        if pd.api.types.is_numeric_dtype(a[col]):
            if not np.allclose(a[col],b[col],rtol=1e-12,atol=1e-10,equal_nan=True):raise ValueError('Real pentad values differ')
        elif not a[col].equals(b[col]):raise ValueError('Real pentad keys differ')
    implementation=hash_file(ROOT/'scripts/data_acquisition/stage1c_climate.py')
    previous=json.loads((STATE/'implementation_compatibility.json').read_text())
    save_json(STATE/'implementation_compatibility_before_adaptive.json',previous)
    save_json(STATE/'implementation_compatibility.json',{'status':'PASS','implementation_sha256':implementation,'scientific_revision':SCIENTIFIC_REVISION,
      'scientific_functions_AST_identical':True,'real_derived_rows_checked':len(sample),'real_pentads_checked':len(a),'retained_partitions_checked':len(retained),
      'change':'Disjoint spatial block ownership, cached source calendar, shared adaptive GEE limits; no scientific function changes.'})
    result={'status':'PASS','functions':checks,'climate_retained_partitions':retained,'actual_derived_rows':len(sample),'actual_pentad_rows':len(a),
      'numerical_tolerance':{'derived_rtol':0,'derived_atol':0,'pentad_rtol':1e-12,'pentad_atol':1e-10}}
    save_json(REPORT/'stage1c_adaptive_equivalence.json',result);print('ADAPTIVE_NUMERICAL_EQUIVALENCE_PASS',len(retained),len(sample),flush=True)

if __name__=='__main__':main()
