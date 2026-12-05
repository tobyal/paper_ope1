"""After catalogue review, rebuild missing GPP/common support without overwriting EVI.

Some verified EVI source windows must be read again for pixel-level pairing;
aggregate means cannot reconstruct the common native support. Measure these
additional reads separately instead of silently omitting their transfer cost.
"""
import argparse,json,uuid,sqlite3
from common import *
from forest_spatial_index import OUT
import build_research_dataset as build

def run(region_id,year=2014):
    assert 2003<=year<=2020
    region=next(r for r in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions'] if r['region_id']==region_id)
    if year==2014:
        review=json.loads((REPORT/'gpp_production_version_review.json').read_text(encoding='utf-8'));assert review['active_catalogue_changed']
    with process_lock(META/f'.modis-partition-{region_id}-{year}.lock',timeout=1):
        db=sqlite3.connect(OUT/'quality_control/processing.sqlite',timeout=60);prior=set()
        for row in db.execute("SELECT id,dataset,region,year,signature,error,utc FROM jobs WHERE state='FAILED' AND region=? AND year=?",(region_id,year)):
            record=dict(zip(['id','dataset','region','year','signature','error','utc'],row));record['error']=safe_error(record['error'])
            suffix=hashlib.sha256(record['utc'].encode()).hexdigest()[:12]
            path=META/'failed_attempt_history'/f"{record['id']}_{suffix}.json"
            if not path.exists():save_json(path,record)
        for signature, in db.execute("SELECT signature FROM jobs WHERE state='VERIFIED' AND region=? AND year=? AND dataset IN ('D3','D4')",(region_id,year)):
            sig=json.loads(signature);prior.update((sig['dataset'],x['item']) for x in sig['sources'])
        db.close();original=build.read_item;path=META/'paired_replay_transfers'/f'{year}_{region_id}.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
        def measured(dataset,item,**kwargs):
            result=original(dataset,item,**kwargs)
            if (dataset,item['id']) in prior:
                record=dict(event_id=uuid.uuid4().hex,utc=now(),dataset=dataset,region=region_id,year=year,source_item=item['id'],reason='verified aggregate retained; raw pixels reread only to obtain native common support',network_payload_bytes=sum(p['network_payload_bytes'] for p in result[1]),assets=result[1])
                with path.open('a',encoding='utf-8') as stream:stream.write(json.dumps(sanitize(record),default=str)+'\n')
            return result
        build.read_item=measured
        try:build.run_modis([region],[year])
        finally:build.read_item=original

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--region',choices=['southeast','northeast'],required=True);p.add_argument('--year',type=int,default=2014);a=p.parse_args();run(a.region,a.year)
