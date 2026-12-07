"""Native D6 annual processing with serialized GEE and explicit source/QA support."""
import json,os,time,concurrent.futures,multiprocessing
import ee,numpy as np,pandas as pd
from common import ROOT,META,hash_file,save_json,process_lock
from stage1c_native_support import BASE,STATE as WEIGHTS,map_support,identity
from stage1c_auxiliary_support import plan_for
from stage1c_climate import budget
from forest_spatial_index import map_year
from server_gee import initialize
import stage1c_auxiliary as auxiliary

original_categorical=auxiliary.categorical_stats
def categorical_with_presence(lc,qc,w,ids,pos):
    frame=original_categorical(lc,qc,w,ids,pos);p=w.pixel_index.to_numpy(int);area=w.area_m2.to_numpy()
    present=((lc>=1)&(lc<=17)).ravel()[p]
    frame['classification_value_present_area_m2']=np.bincount(pos,weights=np.where(present,area,0),minlength=len(ids))
    return frame

def main():
    state=BASE/'quality_control/D6';state.mkdir(parents=True,exist_ok=True)
    with process_lock(state/'.writer.lock',timeout=1):
        while not (WEIGHTS/'D6_weights_complete.json').exists():time.sleep(30)
        initialize();ee.data.setDefaultWorkloadTag('forest-stage1c-landcover');auxiliary.categorical_stats=categorical_with_presence
        plan=plan_for('D6');revision=identity({'driver':hash_file(__file__),'auxiliary':hash_file(auxiliary.__file__),
          'native_plan':hash_file(WEIGHTS/'D6_native_plan.json'),'groups':hash_file(META/'final_dataset_v1/forest_group_registry.parquet')})
        for year in range(2003,2021):
            fy=map_year(year);map_support(fy);budget();date=f'{year}-01-01'
            dest=BASE/'forest_annual_attributes'/f'year={year}'/'landcover.parquet';receipt=state/'dates'/(date+'.json')
            if receipt.exists():
                old=json.loads(receipt.read_text())
                if old['revision']!=revision or hash_file(dest)!=old['sha256']:raise ValueError('D6 annual checkpoint changed')
                continue
            collection=ee.ImageCollection('MODIS/061/MCD12Q1').filterDate(date,f'{year+1}-01-01')
            if collection.size().getInfo()!=1:raise ValueError('Official annual landcover calendar changed')
            source=collection.first();pre=source.select('LC_Type1').projection().getInfo()
            source_metadata=ee.Dictionary({'id':source.id(),'properties':source.toDictionary(source.propertyNames())}).getInfo()
            image=source.select(['LC_Type1','QC']).toUint16().unmask(65535,False);results=[]
            jobs=[(block,year,image,fy,revision,pre) for block in plan['blocks']]
            with concurrent.futures.ProcessPoolExecutor(max_workers=4,mp_context=multiprocessing.get_context('fork'),initializer=initialize_worker) as pool:
                for result in pool.map(process_landcover,jobs):
                    results.append(result)
                    save_json(state/'progress.json',{'date':date,'verified_blocks':len(results),'expected_blocks':len(plan['blocks'])})
            results.sort(key=lambda r:r[0].name);frame=auxiliary.combine([p for p,_ in results],'D6',year,date)
            frame['source_observation_present']=frame.classification_value_present_area_m2>0
            frame['classification_value_present_fraction']=frame.classification_value_present_area_m2.div(frame.target_area_m2.where(frame.target_area_m2>0))
            frame['classification_QA_rejected_area_m2']=(frame.classification_value_present_area_m2-frame.classified_valid_area_m2).clip(lower=0)
            dest.parent.mkdir(parents=True,exist_ok=True);tmp=dest.with_suffix('.parquet.part');frame.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,dest)
            save_json(receipt,{'revision':revision,'date':date,'sha256':hash_file(dest),'rows':len(frame),'native_blocks':len(results),
               'source_metadata':source_metadata,'network_payload_bytes':sum(p['network_payload_bytes'] for _,p in results),'processing_calendar_complete':True,
               'source_presence_definition':'Original LC class code 1..17 before QC; separate from strict QC-accepted area.'})
            print('NATIONAL_D6_ANNUAL_VERIFIED',year,len(frame),flush=True)
        save_json(state/'completion.json',{'status':'PROCESSING_COMPLETE_PENDING_NATIONAL_QA','dataset':'D6'})

def initialize_worker():
    import requests,common
    common.HTTP_SESSION=requests.Session();common.HTTP_SESSION.trust_env=False
    initialize();auxiliary.categorical_stats=categorical_with_presence

def process_landcover(job):
    from stage1c_throttle import slot
    with slot('gee'):return auxiliary.one_landcover(*job)

if __name__=='__main__':main()
