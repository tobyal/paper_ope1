"""Count actual scientific support flags in published production cohorts."""
import datetime as dt,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import pyarrow.parquet as pq
from common import ROOT,REPORT,save_json

def epoch(value):return dt.datetime.fromisoformat(value).timestamp()

def count_cohort(table,start,end):
    result={'partitions':0,'published_rows':0,'flags':{},'files':[]}
    for path in (ROOT/'data/processed/final_research_dataset_v1'/table).rglob('*.parquet'):
        info=path.stat()
        if not start<info.st_mtime<=end:continue
        columns=['source_values_complete'] if table=='climate_daily' else ['eligible_at_map_year']+[p+'_sufficient_valid_forest_area' for p in ['evi','gpp','joint_evi']]
        parquet=pq.ParquetFile(path);result['partitions']+=1;result['files'].append(str(path.relative_to(ROOT)))
        for batch in parquet.iter_batches(columns=columns,batch_size=250000):
            frame=batch.to_pandas();result['published_rows']+=len(frame)
            for column in columns:
                if column=='eligible_at_map_year':continue
                flag=frame[column].fillna(False)
                if table=='ecological_timeseries':flag&=frame.eligible_at_map_year.fillna(False)
                result['flags'][column]=result['flags'].get(column,0)+int(flag.sum())
    result['flag_rows_per_hour']={k:v*3600/(end-start) for k,v in result['flags'].items()}
    return result

def main():
    performance=json.loads((REPORT/'stage1c_performance_optimization.json').read_text());phases={}
    for name,key in [('baseline','baseline'),('optimized','optimized'),('after_direct_route','post_route_production_rates')]:
        window=performance.get(key)
        if not window:continue
        start,end=epoch(window['start_utc']),epoch(window['end_utc'])
        phases[name]={'seconds':end-start,'start_utc':window['start_utc'],'end_utc':window['end_utc'],
          'tables':{table:count_cohort(table,start,end) for table in ['climate_daily','ecological_timeseries']}}
    result={'status':'MEASURED_FROM_REAL_PUBLISHED_FLAGS','definition':'Publication cohorts selected by atomic output file modification time within observed windows, not source observation dates. Window-edge counts can differ from periodic sampler deltas.',
      'climate_flag':'All seven source variables present; retained physical anomalies are not relabelled as QA accepted.',
      'ecology_flag':'Historical forest identity eligible AND original sufficient-valid-forest-area flag (>=50% strict-QA valid target area), independently for EVI/GPP/common support.',
      'missing_values_not_filled':True,'phases':phases}
    save_json(REPORT/'stage1c_valid_throughput.json',result);print(json.dumps({name:{k:{a:b for a,b in v.items() if a!='files'} for k,v in row['tables'].items()} for name,row in phases.items()},indent=2))

if __name__=='__main__':main()
