"""Real national expansion gate at the MODIS latitude-30 tile boundary."""
import calendar,datetime as dt,hashlib,json
import numpy as np,pandas as pd
import common
from common import ROOT,META,REPORT,save_json,hash_file
from forest_spatial_index import grid_record,forest_pieces,native_weights,map_year
from aggregate_evi import aggregate,targets_from_attributes
from stream_stac import discover_year,get_window
from stage1c_stream import read_item
from native_quality_control import evi,gpp,period,observation_doy
from stage1c_moments import merge_moments,merge_pair,merge_burn

OUT=ROOT/'data/processed/final_research_dataset_v1/quality_control/cross_tile_gate'

def footprint(item,af,shape):
    h,w=shape;x0,y0=af*(0,0);x1,y1=af*(w,h)
    return {'source_window_id':item['id']+'|'+str(list(af)[:6])+'|'+str(shape),
            'crs':item['properties']['proj:wkt2'],'bounds':[min(x0,x1),min(y0,y1),max(x0,x1),max(y0,y1)]}

def single_baseline(arrays,masks,weights,targets,prefix):
    shifted=[];offset=0
    for arr,w in zip(arrays,weights):
        f=w.copy();f.pixel_index+=offset;shifted.append(f);offset+=arr.size
    return aggregate(np.concatenate([a.ravel() for a in arrays]),np.concatenate([a.ravel() for a in masks]),pd.concat(shifted),targets,prefix)

def compare(actual,expected,columns):
    keys=['grid_id','forest_type'];a=actual.set_index(keys).sort_index();b=expected.set_index(keys).sort_index()
    deviations={}
    for c in columns:
        if not np.allclose(a[c],b[c],rtol=1e-10,atol=1e-7,equal_nan=True):raise ValueError('Real cross-tile baseline mismatch: '+c)
        d=np.abs(a[c].to_numpy(float)-b[c].to_numpy(float));deviations[c]=float(np.nanmax(d)) if np.isfinite(d).any() else None
    return deviations

def burn_frame(raw,w,targets,start,end):
    day=raw['Burn_Date'];qa=raw['QA'];year=start.year
    valid=(day>=0)&(day<=(366 if calendar.isleap(year) else 365))&((qa&1)==1)&((qa&2)==2)&((qa&4)==0)&((qa>>5)==0)
    # Nonzero burn days must be inside the actual monthly source support.
    valid &= (day==0)|((day>=start.timetuple().tm_yday)&(day<=end.timetuple().tm_yday))
    rows=[]
    for target in targets:
        a=w[(w.grid_id==target['grid_id'])&(w.forest_type==target['forest_type'])]
        p=a.pixel_index.to_numpy(int);area=a.area_m2.to_numpy();good=valid.ravel()[p];burn=good&(day.ravel()[p]>0);d=day.ravel()[p[burn]]
        rows.append(target|dict(valid_observed_area_m2=float(area[good].sum()),burned_area_sum_m2=float(area[burn].sum()),
            source_supported_area_m2=float(area.sum()),burn_doy_min=int(d.min()) if len(d) else np.nan,
            burn_doy_max=int(d.max()) if len(d) else np.nan,valid_pixel_count=int(good.sum()),qa_rejected_pixel_count=int((~good).sum())))
    return pd.DataFrame(rows),valid

def main():
    common.CFG['http_proxy']=None;common.HTTP_SESSION.trust_env=False
    OUT.mkdir(parents=True,exist_ok=True)
    # Preselected geographic tile boundary, unrelated to ecological outcomes.
    region={'region_id':'engineering_lat30_cross_tile','bbox':[118.05,29.95,118.15,30.05]}
    grids=[grid_record(600,2981)];results=[]
    for date in ['2003-07-12','2019-10-16']:
        year=int(date[:4]);fy=map_year(year);_,attrs=forest_pieces(grids,fy);targets=targets_from_attributes(attrs)
        data={};source_records=[]
        for dataset in ['D3','D4']:
            items=[i for i in discover_year(dataset,region,year) if i['properties']['start_datetime'][:10]==date]
            bytile={}
            for item in items:
                try:get_window(item,region['bbox'])
                except ValueError:continue
                tile=(item['properties']['modis:horizontal-tile'],item['properties']['modis:vertical-tile'])
                # Product filename production time is the recorded batch order.
                if tile not in bytile or item['id']>bytile[tile]['id']:bytile[tile]=item
            if len(bytile)<2:raise ValueError('Test did not cross multiple actual tiles')
            data[dataset]={}
            for tile,item in sorted(bytile.items()):
                raw,prov,af,crs=read_item(dataset,item,bbox=region['bbox']);start,end,days=period(item)
                w,index=native_weights(grids,fy,af,crs,next(iter(raw.values())).shape)
                values,valid,qc=evi(raw,start,end) if dataset=='D3' else gpp(raw)
                obs=observation_doy(raw['sur_refl_day_of_year'],start,end)[0] if dataset=='D3' else None
                data[dataset][tile]=(values,valid,w,af,crs,obs,end,footprint(item,af,values.shape))
                source_records.append({'dataset':dataset,'item':item['id'],'assets':prov,'qc':qc,'weights':index})
        eframes=[];gframes=[];arrays_e=[];arrays_g=[];masks=[];weights=[];supports=[];independent=[]
        for tile in sorted(data['D3']):
            a,av,w,af,crs,obs,end,source=data['D3'][tile]
            b,bv,_,bf,bc,_,gend,_=data['D4'][tile]
            if a.shape!=b.shape or crs!=bc or not np.allclose(list(af),list(bf),atol=1e-7,rtol=0):raise ValueError('Paired source grid mismatch')
            both=av&bv&(obs<=gend.timetuple().tm_yday)
            eframes.append(aggregate(a,both,w,targets,'evi'));gframes.append(aggregate(b,both,w,targets,'gpp'))
            arrays_e.append(a);arrays_g.append(b);masks.append(both);weights.append(w);supports.append(source)
        paired=merge_pair(eframes,gframes,supports)
        expected_e=single_baseline(arrays_e,masks,weights,targets,'evi');expected_g=single_baseline(arrays_g,masks,weights,targets,'gpp')
        deviations={}
        for prefix,base in [('evi',expected_e),('gpp',expected_g)]:
            deviations[prefix]=compare(paired,base,[prefix+'_weighted_mean',prefix+'_weighted_std',prefix+'_valid_area_m2',prefix+'_valid_pixel_count'])
        # The rejection is tested on real supports as well as successful merges.
        rejected=False
        try:merge_pair([*eframes,eframes[0]],[*gframes,gframes[0]],[*supports,supports[0]])
        except ValueError:rejected=True
        if not rejected:raise ValueError('Duplicate real tile was accepted')
        paired['date']=date;paired.to_parquet(OUT/f'paired_{date}.parquet',index=False)
        results.append({'date':date,'tiles':len(supports),'joint_valid_area_m2':float(paired.evi_valid_area_m2.sum()),
                        'deviations':deviations,'duplicate_source_rejected':rejected,'source_records':source_records})
        print('REAL_PAIR_GATE',date,len(supports),float(paired.evi_valid_area_m2.sum()),flush=True)
    # A real monthly fire image is merged against one-pass native pixel support.
    year=2003;fy=map_year(year);_,attrs=forest_pieces(grids,fy);targets=targets_from_attributes(attrs)
    items=[i for i in discover_year('D8',region,year) if i['properties']['start_datetime'][:10]=='2003-07-01']
    frames=[];supports=[];all_days=[];all_qa=[];weights=[];provenance=[]
    for item in items:
        try:get_window(item,region['bbox'])
        except ValueError:continue
        raw,prov,af,crs=read_item('D8',item,bbox=region['bbox']);w,index=native_weights(grids,fy,af,crs,raw['Burn_Date'].shape)
        start=dt.date(2003,7,1);end=dt.date(2003,7,31)
        frame,_=burn_frame(raw,w,targets,start,end);frames.append(frame);supports.append(footprint(item,af,raw['Burn_Date'].shape))
        all_days.append(raw['Burn_Date']);all_qa.append(raw['QA']);weights.append(w);provenance.extend(prov)
    if len(supports)<2:raise ValueError('Fire test did not cross multiple tiles')
    merged=merge_burn(frames,supports);shifted=[];offset=0
    for day,w in zip(all_days,weights):
        f=w.copy();f.pixel_index+=offset;shifted.append(f);offset+=day.size
    raw={'Burn_Date':np.concatenate([a.ravel() for a in all_days]),'QA':np.concatenate([a.ravel() for a in all_qa])}
    baseline,_=burn_frame(raw,pd.concat(shifted),targets,start,end)
    deviation=compare(merged,baseline,['valid_observed_area_m2','burned_area_sum_m2','source_supported_area_m2','valid_pixel_count'])
    merged.to_parquet(OUT/'burn_2003-07.parquet',index=False)
    if not any(r['joint_valid_area_m2']>0 for r in results):raise ValueError('Cross-tile pair gate has no actual valid common support')
    save_json(REPORT/'stage1c_cross_tile_gate.json',{'status':'PASS','scope':'engineering gate, not a new pilot project',
        'grid_id':grids[0]['grid_id'],'bbox':region['bbox'],'pair':results,'D8':{'tiles':len(supports),'deviations':deviation,'assets':provenance},
        'comparison':'sum sufficient moments versus one-pass concatenated native-pixel/area baseline',
        'combiner_code_sha256':hash_file(ROOT/'scripts/data_acquisition/stage1c_moments.py')})
    print('REAL_CROSS_TILE_GATE_PASS',flush=True)

if __name__=='__main__':main()
