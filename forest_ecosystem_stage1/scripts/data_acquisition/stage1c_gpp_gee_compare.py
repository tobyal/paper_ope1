"""Same-version GEE distribution check of the 2014 native GPP QA gap."""
import hashlib,json,datetime as dt
from pathlib import Path
import ee,numpy as np
from rasterio.io import MemoryFile
from affine import Affine
from common import ROOT,META,REPORT,save_json,hash_file,safe_error
from server_gee import initialize,download_native
from native_quality_control import gpp

BASE=ROOT/'data/processed/final_research_dataset_v1/quality_control'
OUT=BASE/'gpp_source_audit';PAUSE=BASE/'pause_climate_for_source_validation.request'

def main():
    # Owned coordination marker only; no existing data file is removed.
    PAUSE.write_text('Bounded same-product GPP source validation; sequential GEE requests\n')
    results=[]
    try:
        initialize();ee.data.setDefaultWorkloadTag('forest-stage1c-gpp-source-check')
        source=json.loads((REPORT/'stage1c_gpp_source_investigation.json').read_text())
        for record in source['quality_records']:
            date=record['date'];name=record['region']+'_'+date;proof=OUT/(name+'_gee.json')
            if proof.exists():results.append(json.loads(proof.read_text()));continue
            image=ee.ImageCollection('MODIS/061/MOD17A2HGF').filterDate(date,str(dt.date.fromisoformat(date)+dt.timedelta(days=1))).first()
            info=ee.Dictionary({'projection':image.select('Gpp').projection(),'properties':image.toDictionary()}).getInfo()
            af=record['assets'][0]['native_affine'];shape=record['assets'][0]['shape']
            native=Affine(*info['projection']['transform']);local=Affine(*af)
            c,r=(~native)*(local.c,local.f)
            native_window=native*Affine.translation(round(c),round(r))
            corners=np.array([[0,0],[shape[1],0],[0,shape[0]],[shape[1],shape[0]]]).T
            corner_delta=float(np.max(np.abs(np.asarray(native_window*corners)-np.asarray(local*corners))))
            if not np.allclose([c,r],np.rint([c,r]),rtol=0,atol=1e-6) or corner_delta>1e-4:raise ValueError('GPP native source grids differ beyond coordinate representation precision')
            # Export the GEE grid exactly. Record PC coordinate quantization;
            # never request resampling onto the slightly rounded PC transform.
            af=list(native_window)[:6]
            payload=download_native(image.select(['Gpp','Psn_QC']).toInt32().unmask(-9999,False),
                {'name':'GPP_source_'+name,'crs':info['projection']['crs'],'crs_transform':af,'dimensions':[shape[1],shape[0]],'format':'GEO_TIFF'})
            with MemoryFile(payload) as mem:
                with mem.open() as src:
                    if list(src.shape)!=shape or src.count!=2 or not np.allclose(list(src.transform)[:6],af,rtol=0,atol=1e-7):raise ValueError('GPP export native geometry changed')
                    raw=src.read()
            pc=np.load(OUT/(name+'.npz'));new={'Gpp_500m':raw[0],'Psn_QC_500m':raw[1]};_,valid,qa=gpp(new)
            pc_valid=(pc['Gpp_500m']>=0)&(pc['Gpp_500m']<=30000)
            both_numeric=pc_valid&(new['Gpp_500m']>=0)&(new['Gpp_500m']<=30000)
            np.savez_compressed(OUT/(name+'_gee.npz'),**new)
            result={'region':record['region'],'date':date,'PC_item':record['source_item'],'GEE_collection':'MODIS/061/MOD17A2HGF',
                'GEE_public_source_metadata':info,'GEE_actual_window_affine':af,'PC_GEE_max_corner_difference_m':corner_delta,
                'network_payload_bytes':len(payload),'export_sha256':hashlib.sha256(payload).hexdigest(),
                'PC_valid_pixels':record['valid_pixels'],'GEE_valid_pixels':int(valid.sum()),
                'raw_QA_arrays_identical':bool(np.array_equal(pc['Psn_QC_500m'],new['Psn_QC_500m'])),
                'raw_GPP_arrays_identical':bool(np.array_equal(pc['Gpp_500m'],new['Gpp_500m'])),
                'common_numeric_GPP_pixels':int(both_numeric.sum()),
                'common_numeric_GPP_max_absolute_DN_difference':int(np.abs(pc['Gpp_500m'].astype(np.int32)[both_numeric]-new['Gpp_500m'][both_numeric]).max()) if both_numeric.any() else None,
                'GEE_QA_histogram':{str(k):int(v) for k,v in zip(*np.unique(new['Psn_QC_500m'],return_counts=True))},
                'GEE_QA':qa,'production_batch_equivalence':'GEE metadata does not establish exact original HDF producer batch; retain metadata and pixel comparison separately'}
            save_json(proof,result);results.append(result);print('GPP_GEE_SOURCE_CHECK',name,record['valid_pixels'],int(valid.sum()),flush=True)
        save_json(REPORT/'stage1c_gpp_GEE_distribution_check.json',{'status':'COMPLETE','results':results,
            'qa_unchanged':True,'source_product_unchanged':True,'no_source_replacement_activated_by_this_probe':True})
    except Exception as exc:
        save_json(REPORT/'stage1c_gpp_GEE_distribution_check.json',{'status':'BLOCKED','error':safe_error(exc),'completed_windows':results})
        print('GPP_GEE_CHECK_BLOCKED',type(exc).__name__,flush=True)
    finally:
        if PAUSE.exists():PAUSE.unlink()

if __name__=='__main__':main()
