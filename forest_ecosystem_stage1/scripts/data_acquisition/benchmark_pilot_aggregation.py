"""Local-only two-region processing benchmark; scientific values not modified."""
import json,time,statistics
import pandas as pd,numpy as np
from common import *
import forest_spatial_index as spatial
from build_research_dataset import grids_for
from stream_stac import discover_year,get_window,read_item
from native_quality_control import evi,gpp,period,QC_SHA
from aggregate_evi import aggregate,targets_from_attributes
from verify_aggregation import Meter

def run():
    regions=json.loads((META/'pilot_regions.json').read_text())['regions'];rows=[]
    original=spatial.OUT;spatial.OUT=original/'quality_control/resource_benchmark'
    try:
        for region in regions:
            date='2003-07-20' if region['region_id']=='southeast' else '2003-01-01'
            grids=grids_for(region);_,attrs=spatial.forest_pieces(grids,2000);targets=targets_from_attributes(attrs)
            for dataset in ['D3','D4']:
                items=[]
                for item in discover_year(dataset,region,2003):
                    if item['properties']['start_datetime'][:10]!=date:continue
                    try:get_window(item,region['bbox']);items.append(item)
                    except ValueError:pass
                assert len(items)==1
                raw,provenance,af,crs=read_item(dataset,items[0],bbox=region['bbox'])
                assert all(p['source_mode']=='verified_existing_native_window' and p['network_payload_bytes']==0 for p in provenance)
                shape=next(iter(raw.values())).shape;start,end,days=period(items[0]);prefix='evi' if dataset=='D3' else 'gpp'
                cpu=time.process_time()
                with Meter() as meter:weights,index=spatial.native_weights(grids,2000,af,crs,shape,cache=False)
                weight_cpu=time.process_time()-cpu
                original_path=original/'forest_grid/weights'/Path(index['path']).name
                pd.testing.assert_frame_equal(pd.read_parquet(original_path),weights,check_exact=True)
                trials=[];cpu_trials=[]
                with Meter() as agg_meter:
                    for _ in range(12):
                        tick=time.perf_counter();cpu=time.process_time()
                        values,mask,quality=evi(raw,start,end) if dataset=='D3' else gpp(raw)
                        frame=aggregate(values,mask,weights,targets,prefix,raw.get('sur_refl_day_of_year'))
                        trials.append(time.perf_counter()-tick);cpu_trials.append(time.process_time()-cpu)
                rows.append(dict(dataset=dataset,region=region['region_id'],date=date,grid_count=len(grids),native_pixels=int(np.prod(shape)),sparse_weight_rows=len(weights),weight_construction_wall_seconds=meter.seconds,weight_construction_cpu_seconds=weight_cpu,qa_aggregate_median_wall_seconds=statistics.median(trials),qa_aggregate_median_cpu_seconds=statistics.median(cpu_trials),qa_aggregate_max_wall_seconds=max(trials),process_sampled_peak_rss_bytes=max(meter.peak,agg_meter.peak),network_payload_bytes=0,repetitions=len(trials),original_weights_exactly_equal=True,qa_sha256=QC_SHA,scope='local QA and aggregation; excludes source network, final export, national spatial-index scaling'))
    finally:spatial.OUT=original
    pd.DataFrame(rows).to_csv(REPORT/'pilot_processing_resource_benchmark.csv',index=False)
    print(json.dumps(rows))

if __name__=='__main__':run()
