import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
from common import REPORT,META,save_json,hash_file
source=REPORT/'stage1c_gpp_GEE_distribution_check.json';report=json.loads(source.read_text());rows=report['results']
summary={'status':report['status'],'comparison_report_sha256':hash_file(source),'windows':len(rows),
 'controls_2013_2015':[{'region':r['region'],'date':r['date'],'GPP_identical':r['raw_GPP_arrays_identical'],'QA_identical':r['raw_QA_arrays_identical'],
   'PC_valid':r['PC_valid_pixels'],'GEE_valid':r['GEE_valid_pixels'],'max_numeric_DN_difference':r['common_numeric_GPP_max_absolute_DN_difference']} for r in rows if r['date'][:4]!='2014'],
 'year_2014':[{'region':r['region'],'date':r['date'],'PC_valid':r['PC_valid_pixels'],'GEE_valid':r['GEE_valid_pixels'],
   'raw_GPP_identical':r['raw_GPP_arrays_identical'],'raw_QA_identical':r['raw_QA_arrays_identical'],'max_DN_difference':r['common_numeric_GPP_max_absolute_DN_difference']} for r in rows if r['date'][:4]=='2014'],
 'same_original_HDF_production_batch_verified':False,
 'conclusion':'Same official MOD17A2HGF.061 distributions differ for tested 2014 native pixels. Exact HDF batch equivalence remains unverified; do not attribute a specific conversion defect.'}
save_json(REPORT/'stage1c_gpp_distribution_summary.json',summary);print(json.dumps(summary,indent=2))
