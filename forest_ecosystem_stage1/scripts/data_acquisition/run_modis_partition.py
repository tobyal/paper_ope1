"""Bounded pilot worker with explicit, non-overlapping region/year locks."""
import argparse,json
from contextlib import ExitStack
from common import *
from build_research_dataset import run_modis
from native_quality_control import QC_SHA

def main():
    p=argparse.ArgumentParser();p.add_argument('--region',required=True,choices=['southeast','northeast']);p.add_argument('--start',type=int,required=True);p.add_argument('--end',type=int,required=True);a=p.parse_args()
    assert 2003<=a.start<=a.end<=2020
    for name in ['streaming_validation_result.json','temporal_boundary_validation.json']:
        validation=json.loads((REPORT/name).read_text());assert validation['status']=='PASS' and validation['qa_sha256']==QC_SHA
    region=next(r for r in json.loads((META/'pilot_regions.json').read_text())['regions'] if r['region_id']==a.region)
    with ExitStack() as stack:
        for year in range(a.start,a.end+1):stack.enter_context(process_lock(META/f'.modis-partition-{a.region}-{year}.lock',timeout=1))
        run_modis([region],range(a.start,a.end+1))

if __name__=='__main__':main()
