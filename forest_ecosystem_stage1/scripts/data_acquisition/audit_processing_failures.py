"""Keep failed attempts; resolve them only against complete actual date outputs."""
import sqlite3,json,datetime as dt
import pandas as pd
from common import *
from forest_spatial_index import OUT

def run():
    c=sqlite3.connect(OUT/'quality_control/processing.sqlite');regions={r['region_id']:r for r in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions']};cache={};rows=[]
    folders={'D2':'era5_daily','D3':'evi_8day','D4':'gpp_8day','PAIR':'quality_control/paired_8day','D6':'forest_attributes','D8':'disturbances'}
    fields=['id','dataset','region','year','signature','error','utc']
    attempts={(row[0],row[-1]):dict(zip(fields,row)) for row in c.execute("SELECT id,dataset,region,year,signature,error,utc FROM jobs WHERE state='FAILED'")}
    for path in (META/'failed_attempt_history').glob('*.json'):
        record=json.loads(path.read_text(encoding='utf-8'));attempts.setdefault((record['id'],record['utc']),record)
    for record in attempts.values():
        key,dataset,region,year,signature,error,utc=[record[k] for k in fields]
        sig=json.loads(signature);slot=(dataset,region,year)
        if slot not in cache:
            p=OUT/folders[dataset]/f'year={year}'/f'{region}.parquet';f=pd.read_parquet(p) if p.exists() else pd.DataFrame();good=set()
            if len(f):
                expected={(g,k) for g in regions[region]['grid_ids'] for k in ['natural','planted']} if dataset!='D2' else set(regions[region]['grid_ids'])
                for date,part in f.groupby('date'):
                    found=set(zip(part.grid_id,part.forest_type)) if dataset!='D2' else set(part.grid_id)
                    if found==expected and len(part)==len(expected):good.add(date)
            cache[slot]=good
        if 'date' in sig:required={sig['date']}
        elif 'chunk_start' in sig:required=set(pd.date_range(sig['chunk_start'],sig['chunk_end']).strftime('%Y-%m-%d'))
        elif dataset=='D2':required=set(pd.date_range(f'{year}-01-01',f'{year}-12-31').strftime('%Y-%m-%d'))
        else:required={f'{year}-01-01'}
        resolved=required<=cache[slot]
        reason='RESOLVED_BY_VERIFIED_OUTPUT' if resolved else 'UNRESOLVED_EXPECTED_OUTPUT_MISSING'
        if resolved and 'Multiple source versions' in error:reason='RESOLVED_BY_REVIEWED_PRODUCTION_SELECTION'
        rows.append(dict(failed_processing_id=key,dataset=dataset,region=region,year=year,date=sig.get('date'),failed_utc=utc,original_error=safe_error(error),required_dates=len(required),verified_dates=len(required&cache[slot]),resolution=reason,resolved=resolved,failed_attempt_preserved=True))
    frame=pd.DataFrame(rows);frame.to_csv(REPORT/'processing_failure_resolution.csv',index=False)
    summary=dict(utc=now(),historical_failed_attempts=len(rows),resolved=sum(r['resolved'] for r in rows),unresolved=sum(not r['resolved'] for r in rows),old_failure_records_deleted=False)
    publish_errors=[]
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempt_errors'").fetchone():
        for key,error,utc in c.execute('SELECT processing_id,error,utc FROM attempt_errors'):
            state=c.execute('SELECT state FROM jobs WHERE id=?',(key,)).fetchone()
            publish_errors.append(dict(processing_id=key,error=safe_error(error),utc=utc,verified_checkpoint_retained=bool(state and state[0]=='VERIFIED')))
    pd.DataFrame(publish_errors,columns=['processing_id','error','utc','verified_checkpoint_retained']).to_csv(REPORT/'processing_publish_attempt_errors.csv',index=False)
    summary.update(separately_recorded_attempt_errors=len(publish_errors),verified_checkpoints_after_attempt_error=sum(r['verified_checkpoint_retained'] for r in publish_errors))
    save_json(REPORT/'processing_failure_resolution.json',summary);print(json.dumps(summary))

if __name__=='__main__':run()
