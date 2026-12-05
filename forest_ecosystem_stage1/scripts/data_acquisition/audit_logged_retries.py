"""Audit native-read failures even when an earlier aggregate stayed verified."""
import json
import pandas as pd
from common import *
from forest_spatial_index import OUT

def run():
    regions={r['region_id']:r for r in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions']};cache={};rows=[]
    def complete(ds,region,date):
        slot=(ds,region,date[:4])
        if slot not in cache:
            folder={'D3':'evi_8day','D4':'gpp_8day','PAIR':'quality_control/paired_8day'}[ds]
            path=OUT/folder/f'year={date[:4]}'/f'{region}.parquet'
            frame=pd.read_parquet(path);expected={(gid,kind) for gid in regions[region]['grid_ids'] for kind in ['natural','planted']}
            cache[slot]={date for date,part in frame.groupby('date') if len(part)==len(expected) and set(zip(part.grid_id,part.forest_type))==expected}
        return date in cache[slot]
    for line in (LOG/'data_acquisition.log').read_text(encoding='utf-8').splitlines():
        event=json.loads(line)
        if event.get('event')!='MODIS_STREAM_FAILED':continue
        ds,region,date=event['dataset'],event['region'],event['date']
        individual=complete(ds,region,date);paired=complete('PAIR',region,date)
        rows.append(dict(utc=event['utc'],dataset=ds,region=region,date=date,error=safe_error(event['error']),individual_output_complete=individual,paired_output_complete=paired,resolved=individual and paired))
    pd.DataFrame(rows).to_csv(REPORT/'logged_native_read_failure_resolution.csv',index=False)
    report=dict(utc=now(),logged_native_read_failures=len(rows),resolved=sum(r['resolved'] for r in rows),unresolved=sum(not r['resolved'] for r in rows),scope='MODIS_STREAM_FAILED log events, including failed pairing rereads of already verified EVI/GPP aggregates',overlaps_checkpoint_failure_table=True,counts_must_not_be_added_to_checkpoint_failures=True)
    save_json(REPORT/'logged_native_read_failure_resolution.json',report);print(json.dumps(report))

if __name__=='__main__':run()
