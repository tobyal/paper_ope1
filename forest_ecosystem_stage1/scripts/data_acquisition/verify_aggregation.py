"""Real-data Method A/B experiment; retained raw inputs are read-only."""
import json,time,threading,math
import numpy as np,pandas as pd,psutil
from pyproj import Transformer
from common import *
from stream_stac import read_item,get_window,local_asset,ASSETS
from forest_spatial_index import *
from native_quality_control import evi,gpp,period,QC_SHA,QC_VERSION
from aggregate_evi import aggregate,targets_from_attributes

class Meter:
    def __enter__(self):
        self.start=time.monotonic();self.peak=psutil.Process().memory_info().rss;self.stop=threading.Event()
        def sample():
            while not self.stop.wait(.02):self.peak=max(self.peak,psutil.Process().memory_info().rss)
        self.thread=threading.Thread(target=sample,daemon=True);self.thread.start();return self
    def __exit__(self,*args):self.stop.set();self.thread.join();self.seconds=time.monotonic()-self.start

def sample_grids(item,win):
    af=Affine(*item['properties']['proj:transform'])*Affine.translation(win.col_off,win.row_off)
    p=transform_geometry(Transformer.from_crs(item['properties']['proj:wkt2'],'EPSG:4326',always_xy=True).transform,rectangle_poly(af,0,0,win.height,win.width))
    w,s,e,n=p.bounds;c0,r0=(~ERA)*(w,n);c1,r1=(~ERA)*(e,s)
    return [grid_record(r,c) for r in range(math.floor(r0),math.ceil(r1)) for c in range(math.floor(c0),math.ceil(c1))]

def run():
    rows=[];details=[];frames=[];pairdata={}
    for year in [2003,2010,2018,2020]:
        for dataset in ['D3','D4']:
            item=json.loads((META/f'{dataset}_items_{year}.json').read_text())['features'][0]
            win=get_window(item,CFG['pilot_bbox']);grids=sample_grids(item,win);fy=map_year(year)
            _,attrs=forest_pieces(grids,fy);targets=targets_from_attributes(attrs)
            data={};statistics={};results={}
            for method,remote in [('A',False),('B',True)]:
                with Meter() as meter:
                    raw,provenance,af,crs=read_item(dataset,item,window=win,force_remote=remote)
                    if method=='A' and any(p['source_mode']!='verified_existing_native_window' for p in provenance):raise ValueError('Method A must reuse verified existing raw samples')
                    weights,index=native_weights(grids,fy,af,crs,next(iter(raw.values())).shape)
                    start,end,days=period(item);values,valid,qc=evi(raw,start,end) if dataset=='D3' else gpp(raw)
                    frame=aggregate(values,valid,weights,targets,'evi' if dataset=='D3' else 'gpp',raw.get('sur_refl_day_of_year'))
                    frame['date']=str(start);frame['period_start']=str(start);frame['period_end']=str(end);frame['period_days']=days;frame['source_item']=item['id'];frame['method']=method
                    path=OUT/'quality_control/raw_vs_streaming'/f'{dataset}_{year}_{method}.parquet';path.parent.mkdir(parents=True,exist_ok=True);frame.to_parquet(path,index=False)
                data[method]=(raw,values,valid,qc,weights);results[method]=frame
                stats=dict(dataset=dataset,year=year,method=method,source_item=item['id'],valid_native_pixels=int(valid.sum()),forest_valid_pixel_contributions=int(frame[('evi' if dataset=='D3' else 'gpp')+'_valid_pixel_count'].sum()),valid_forest_area_m2=float(frame.weight_sum.sum()),network_payload_bytes=sum(p['network_payload_bytes'] for p in provenance),network_scope='current experiment HTTP response bodies; original Method A historical transfer unmeasured',persistent_structured_bytes=path.stat().st_size,existing_raw_window_bytes=sum(Path(p['source_path']).stat().st_size for p in provenance if p.get('source_path')),temporary_peak_disk_bytes=0,process_peak_rss_bytes=meter.peak,runtime_seconds=meter.seconds,output_sha256=hash_file(path),output_path=str(path),grid_count=len(grids),date_count=1)
                rows.append(stats);details.append(dict(dataset=dataset,year=year,method=method,qc=qc,source_provenance=provenance,spatial_index=index,qa_sha256=QC_SHA))
            for key in ASSETS[dataset]:
                if not np.array_equal(data['A'][0][key],data['B'][0][key]):raise ValueError('Offline/stream raw mismatch: '+key)
            if not np.array_equal(data['A'][2],data['B'][2]) or data['A'][3]!=data['B'][3]:raise ValueError('Offline/stream QA mismatch')
            numeric=results['A'].select_dtypes(include=[np.number]).columns
            if not np.allclose(results['A'][numeric],results['B'][numeric],rtol=0,atol=1e-10,equal_nan=True):raise ValueError('Offline/stream aggregate mismatch')
            for row in rows[-2:]:row.update(raw_arrays_equal=True,qa_equal=True,aggregation_equal_atol_1e10=True)
            pairdata[(year,dataset)]=(data['A'],targets,af,crs,win)
            log('RAW_STREAM_VALIDATED',dataset=dataset,year=year,valid_pixels=int(data['A'][2].sum()))
    pairs=[]
    for year in [2003,2010,2018,2020]:
        (a,targets,af,crs,win)=pairdata[(year,'D3')];(b,_,bf,bcrs,bwin)=pairdata[(year,'D4')]
        if af!=bf or crs!=bcrs or win!=bwin:raise ValueError('Cannot pair unequal native support')
        common=a[2]&b[2]
        ea=aggregate(a[1],common,a[4],targets,'evi');ga=aggregate(b[1],common,a[4],targets,'gpp')
        if not np.allclose(ea.weight_sum,ga.weight_sum,rtol=0,atol=1e-8):raise ValueError('Common-support area differs')
        ea['gpp_weighted_mean']=ga.gpp_weighted_mean;ea['gpp_valid_area_m2']=ga.gpp_valid_area_m2;ea['year']=year;pairs.append(ea)
    pd.DataFrame(rows).to_csv(REPORT/'raw_vs_streaming_comparison.csv',index=False)
    pd.concat(pairs).to_parquet(OUT/'quality_control/paired_support_validation.parquet',index=False)
    save_json(REPORT/'streaming_validation_details.json',details)
    save_json(REPORT/'streaming_validation_result.json',dict(status='PASS',datasets=['D3','D4'],years=[2003,2010,2018,2020],pairs=8,absolute_tolerance=1e-10,raw_values_equal=True,qa_equal=True,aggregates_equal=True,paired_support_validated=True,continuous_coverage_claim=False,qa_sha256=QC_SHA))

if __name__=='__main__':run()
