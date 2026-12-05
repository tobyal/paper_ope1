"""Retain real anomaly windows and compare disk/memory QA and area moments."""
import datetime as dt,json,hashlib
import numpy as np,pandas as pd,rasterio
from common import *
from stream_stac import read_item,discover_year,get_window,window_key
from forest_spatial_index import forest_pieces,native_weights,map_year,OUT
from build_research_dataset import grids_for
from native_quality_control import evi,period,observation_doy,QC_SHA
from aggregate_evi import aggregate,targets_from_attributes
from verify_downloads import raster_info

def run():
    regions={r['region_id']:r for r in json.loads((META/'pilot_regions.json').read_text())['regions']}
    results=[];proofs=[]
    for rid,year,doy in [('southeast',2003,361),('southeast',2008,361),('southeast',2012,177),('northeast',2003,361)]:
        region=regions[rid];date=dt.date(year,1,1)+dt.timedelta(days=doy-1)
        items=[]
        for item in discover_year('D3',region,year):
            if item['properties']['start_datetime'][:10]!=str(date):continue
            try:get_window(item,region['bbox']);items.append(item)
            except ValueError:pass
        assert len(items)==1;item=items[0];win=get_window(item,region['bbox'])
        raw,provenance,af,crs=read_item('D3',item,window=win)
        for asset,arr in raw.items():
            p=next(x for x in provenance if x['source_asset']==asset);path=RAW/'representative_samples'/window_key('D3',item,asset,win)/(asset+'.tif')
            proof=verified(path)
            if not proof:
                ensure_space(path,arr.nbytes);part=path.with_suffix('.tif.part')
                with rasterio.open(part,'w',driver='GTiff',width=arr.shape[1],height=arr.shape[0],count=1,dtype=arr.dtype,crs=crs,transform=af,nodata=p['raw_nodata'],compress='deflate') as dst:
                    dst.write(arr,1);dst.scales=(p['source_scale_metadata'],);dst.descriptions=(asset,)
                with rasterio.open(part) as src:assert np.array_equal(src.read(1),arr)
                os.replace(part,path)
                proof=p|dict(path=str(path),dataset='D3',status='SAMPLE_VERIFIED',actual_bytes=path.stat().st_size,sha256=hash_file(path),raster=raster_info(path),retention='LEVEL_1_PERMANENT_TEMPORAL_ANOMALY',region=rid,no_resampling=True)
                save_json(path.with_suffix('.tif.verified.json'),proof);ledger(proof)
            proofs.append(proof)
        disk,dp,_,_=read_item('D3',item,window=win)
        assert all(p['source_mode']=='verified_existing_native_window' for p in dp)
        assert all(np.array_equal(raw[k],disk[k]) for k in raw)
        start,end,days=period(item);obs,obsvalid=observation_doy(raw['sur_refl_day_of_year'],start,end)
        values,valid,qc=evi(raw,start,end);dv,dm,dq=evi(disk,start,end)
        assert np.array_equal(valid,dm) and np.allclose(values,dv,rtol=0,atol=1e-10,equal_nan=True) and qc==dq
        grids=grids_for(region);fy=map_year(year);_,attrs=forest_pieces(grids,fy);targets=targets_from_attributes(attrs)
        weights,index=native_weights(grids,fy,af,crs,values.shape)
        a=aggregate(values,valid,weights,targets,'evi',obs);b=aggregate(dv,dm,weights,targets,'evi',obs)
        pd.testing.assert_frame_equal(a,b,check_exact=True)
        limit=(dt.date(year,12,31)-dt.date(year,1,1)).days+1
        result=dict(region=rid,item=item['id'],source_start=item['properties']['start_datetime'],source_end=item['properties']['end_datetime'],actual_eight_day_start=str(start),actual_eight_day_end=str(end),actual_period_days=days,qa_sha256=QC_SHA,raw_equal=True,qa_equal=True,aggregate_equal=True,quality_control=qc,next_year_native_observations=int((obsvalid&(obs>limit)).sum()),next_year_QA_valid=int((valid&(obs>limit)).sum()),joint_GPP_temporal_mask_excludes_next_year=True,valid_forest_area_m2=float(a.weight_sum.sum()),network_payload_bytes=sum(p['network_payload_bytes'] for p in provenance),representative_source_provenance=provenance)
        results.append(result);log('TEMPORAL_WINDOW_VALIDATED',region=rid,date=str(date),next_year_valid=result['next_year_QA_valid'])
    save_json(META/'stage1b_temporal_representative_samples.json',proofs)
    save_json(REPORT/'temporal_boundary_validation.json',dict(status='PASS',qa_sha256=QC_SHA,results=results,observed_source_discrepancy_cause='not inferred',retained_raw_assets=len(proofs)))

if __name__=='__main__':run()
