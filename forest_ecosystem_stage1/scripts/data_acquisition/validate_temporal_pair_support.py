"""Actual year-end native EVI/GPP support versus stored paired area moments."""
import json
import numpy as np,pandas as pd,rasterio
from common import *
from stream_stac import discover_year,read_item,get_window,window_key
from native_quality_control import evi,gpp,period,observation_doy,QC_SHA
from forest_spatial_index import OUT,forest_pieces,native_weights
from build_research_dataset import grids_for
from aggregate_evi import aggregate,targets_from_attributes
from verify_downloads import raster_info

def run():
    rows=[]
    for region in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions']:
        data={}
        for dataset in ['D3','D4']:
            items=[]
            for item in discover_year(dataset,region,2003):
                if item['properties']['start_datetime'][:10]!='2003-12-27':continue
                try:get_window(item,region['bbox']);items.append(item)
                except ValueError:pass
            assert len(items)==1;item=items[0];win=get_window(item,region['bbox']);raw,provenance,af,crs=read_item(dataset,item,window=win)
            if dataset=='D3':assert all(p['network_payload_bytes']==0 for p in provenance)
            for asset,a in raw.items():
                p=next(x for x in provenance if x['source_asset']==asset);dest=RAW/'representative_samples'/window_key(dataset,item,asset,win)/(asset+'.tif')
                if verified(dest):continue
                ensure_space(dest,a.nbytes);part=dest.with_suffix('.tif.part')
                with rasterio.open(part,'w',driver='GTiff',width=a.shape[1],height=a.shape[0],count=1,dtype=a.dtype,crs=crs,transform=af,nodata=p['raw_nodata'],compress='deflate') as out:out.write(a,1);out.scales=(p['source_scale_metadata'],)
                with rasterio.open(part) as check:assert np.array_equal(a,check.read(1))
                os.replace(part,dest);proof=p|dict(path=str(dest),dataset=dataset,status='SAMPLE_VERIFIED',actual_bytes=dest.stat().st_size,sha256=hash_file(dest),raster=raster_info(dest),retention='LEVEL_1_YEAR_END_COMMON_SUPPORT',region=region['region_id'],no_resampling=True)
                save_json(dest.with_suffix('.tif.verified.json'),proof);ledger(proof)
            start,end,days=period(item);value,valid,qc=evi(raw,start,end) if dataset=='D3' else gpp(raw);data[dataset]=(raw,value,valid,af,crs,end,provenance)
        a,ev,em,af,crs,eend,_=data['D3'];b,gv,gm,bf,bcrs,gend,_=data['D4'];assert af==bf and crs==bcrs and ev.shape==gv.shape
        obs,_=observation_doy(a['sur_refl_day_of_year'],__import__('datetime').date(2003,12,27),eend)
        spatial=em&gm;common=spatial&(obs<=gend.timetuple().tm_yday)
        grids=grids_for(region);_,attrs=forest_pieces(grids,2000);weights,index=native_weights(grids,2000,af,crs,ev.shape);targets=targets_from_attributes(attrs)
        expected=aggregate(ev,common,weights,targets,'evi');carbon=aggregate(gv,common,weights,targets,'gpp');expected['gpp_weighted_mean']=carbon.gpp_weighted_mean;expected['gpp_valid_area_m2']=carbon.gpp_valid_area_m2
        with process_lock(META/'.processing-export.lock'):
            actual=pd.read_parquet(OUT/'quality_control/paired_8day/year=2003'/f'{region["region_id"]}.parquet');actual=actual[actual.date=='2003-12-27']
        keys=['grid_id','forest_type'];actual=actual.set_index(keys).sort_index();expected=expected.set_index(keys).sort_index()
        columns=['evi_weighted_mean','evi_weighted_std','evi_valid_area_m2','weight_sum','weighted_sum','weighted_sum_of_squares','gpp_weighted_mean','gpp_valid_area_m2']
        assert list(actual.index)==list(expected.index) and np.allclose(actual[columns],expected[columns],rtol=0,atol=1e-10,equal_nan=True)
        rows.append(dict(region=region['region_id'],date='2003-12-27',EVI_period_end=str(eend),GPP_period_end=str(gend),spatial_only_joint_native_pixels=int(spatial.sum()),temporally_valid_joint_native_pixels=int(common.sum()),next_year_joint_pixels_excluded=int((spatial&~common).sum()),paired_valid_forest_area_m2=float(expected.weight_sum.sum()),saved_results_equal=True,absolute_tolerance=1e-10,source_provenance={d:data[d][-1] for d in data}))
    save_json(REPORT/'year_end_common_support_validation.json',dict(status='PASS',qa_sha256=QC_SHA,regions=rows,raw_representatives_retained=True))
    print(json.dumps([{k:v for k,v in r.items() if k!='source_provenance'} for r in rows]))

if __name__=='__main__':run()
