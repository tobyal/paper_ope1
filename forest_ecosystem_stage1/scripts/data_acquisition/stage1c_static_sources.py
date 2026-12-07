"""Acquire only SRTM/Hansen tiles intersecting the frozen national grid domain."""
import base64,concurrent.futures,json,math,re,time,os
import numpy as np,pandas as pd,rasterio
import common
from common import ROOT,RAW,META,REPORT,download,hash_file,save_json,request,safe_error,process_lock
from stage1c_climate import budget

STATE=ROOT/'data/processed/final_research_dataset_v1/quality_control/static_sources'

def verify_one(item):
    dataset=item['dataset'];path=RAW/('srtm' if dataset=='D7' else 'hansen')/item['filename']
    receipt=STATE/(item['filename']+'.json')
    if receipt.exists():
        prior=json.loads(receipt.read_text())
        if prior.get('status')=='VERIFIED' and path.exists() and hash_file(path)==prior['sha256']:return prior
    record={'dataset':dataset,'source_url':item['url'],'filename':item['filename'],'path':str(path),'original_catalogue_path':item['path']}
    try:
        row=item|{'path':str(path),'selection':'frozen national grid intersection; no ecological outcome selection'}
        if not path.exists():
            response=request('HEAD',item['url']);response.raise_for_status()
            row['expected_bytes']=int(response.headers['Content-Length'])
            md5=re.search(r'(?:^|,\s*)md5=([^,]+)',response.headers.get('x-goog-hash',''))
            if md5:row['checksum']='md5:'+base64.b64decode(md5[1]).hex()
        proof=download(row)
        with rasterio.open(path) as ds:
            native={'shape':list(ds.shape),'crs':str(ds.crs),'transform':list(ds.transform)[:6],'nodata':ds.nodata,'dtype':ds.dtypes[0]}
            if ds.count!=1 or str(ds.crs)!='EPSG:4326':raise ValueError('Unexpected native static geometry')
            # Read one native block now; all required blocks are decoded by the
            # later terrain/loss processor. Do not claim a full-raster QA here.
            first_window=next(ds.block_windows(1))[1];a=ds.read(1,window=first_window)
            native['first_block_decoded_shape']=list(a.shape)
        record.update(status='VERIFIED',sha256=proof['sha256'],actual_bytes=path.stat().st_size,native=native,
                      raw_file_reused=bool(proof.get('downloaded_utc') and proof.get('path')!=str(path)))
    except Exception as exc:record.update(status='BLOCKED',error=safe_error(exc),exception_type=type(exc).__name__)
    save_json(receipt,record);print('STATIC_SOURCE',record['status'],item['filename'],flush=True);return record

def main():
    common.CFG['http_proxy']=os.environ.get('FOREST_STATIC_PROXY');common.CFG['proxy_domains']=['opentopography.s3.sdsc.edu'];common.HTTP_SESSION.trust_env=False;STATE.mkdir(parents=True,exist_ok=True)
    with process_lock(STATE/'.writer.lock',timeout=1):
        grids=pd.read_parquet(META/'final_dataset_v1/spatial_grid_registry.parquet');srtm=set();hansen=set()
        for g in grids.itertuples():
            for south in range(math.floor(g.latitude-.05),math.floor(g.latitude+.05)+1):
                for west in range(math.floor(g.longitude-.05),math.floor(g.longitude+.05)+1):srtm.add((south,west))
            for south in range(10*math.floor((g.latitude-.05)/10),10*math.floor((g.latitude+.05)/10)+1,10):
                for west in range(10*math.floor((g.longitude-.05)/10),10*math.floor((g.longitude+.05)/10)+1,10):hansen.add((south+10,west))
        d7=json.loads((META/'D7_tiles.json').read_text());d9=json.loads((META/'D9_tiles.json').read_text())
        selected=[r for r in d7 if (r['south'],r['west']) in srtm]+[r for r in d9 if (r['north'],r['west']) in hansen]
        # Finish existing partial files first, then unblock the independent loss
        # processor before the remaining terrain queue. Scope is unchanged.
        selected.sort(key=lambda r:(0 if (RAW/('srtm' if r['dataset']=='D7' else 'hansen')/(r['filename']+'.part')).exists() else 1,
                                    0 if r['dataset']=='D9' else 1,r['filename']))
        missing=sorted(srtm-{(r['south'],r['west']) for r in d7})
        plan={'selected_SRTM_tiles':len(srtm),'matched_SRTM_tiles':sum(r['dataset']=='D7' for r in selected),
              'Hansen_tile_pairs':len(hansen),'Hansen_files':sum(r['dataset']=='D9' for r in selected),
              'missing_SRTM_catalogue_tiles':missing,'sources':selected,'domain_sha256':hash_file(META/'final_dataset_v1/spatial_grid_registry.parquet')}
        save_json(STATE/'source_plan.json',plan);budget()
        results=[]
        # One bounded file group at a time, independent files only.
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for offset in range(0,len(selected),16):
                budget()
                results.extend(pool.map(verify_one,selected[offset:offset+16]))
                save_json(STATE/'progress.json',{'completed_files':len(results),'expected_files':len(selected),
                    'verified_files':sum(r['status']=='VERIFIED' for r in results),'blocked_files':sum(r['status']!='VERIFIED' for r in results)})
        # Recheck all nine previously unmatched planning cells, even if excluded
        # by the exact frozen forest domain; classification follows land evidence.
        historical=[(20,108),(20,111),(22,119),(23,118),(25,120),(33,121),(38,122),(38,123),(39,120)]
        gaps=[]
        for south,west in sorted(set(missing)|set(historical)):
            url=f'https://opentopography.s3.sdsc.edu/raster/SRTM_GL1/SRTM_GL1_srtm/N{south:02d}E{west:03d}.tif'
            r=request('HEAD',url)
            record={'south':south,'west':west,'source_http_status':r.status_code,'required_by_frozen_grid_domain':(south,west) in srtm,
                    'within_SRTM_latitudinal_coverage':-56<=south<60,'classification':'UNRESOLVED_PENDING_LAND_MASK_EVIDENCE'}
            north=(south//10+1)*10;hw=(west//10)*10
            hp=RAW/'hansen'/f'Hansen_GFC-2025-v1.13_datamask_{north:02d}N_{hw:03d}E.tif'
            if hp.exists():
                with rasterio.open(hp) as ds:
                    window=rasterio.windows.from_bounds(west,south,west+1,south+1,ds.transform).round_offsets().round_lengths()
                    mask=ds.read(1,window=window);hist={str(k):int(v) for k,v in zip(*np.unique(mask,return_counts=True))}
                record['Hansen_native_datamask_histogram']=hist;record['land_evidence_source_sha256']=hash_file(hp)
                if mask.size and np.all(mask==2):record['classification']='NONLAND_IN_HANSEN_DATAMASK'
                elif np.any(mask==1) and r.status_code==404:record['classification']='SRTM_SOURCE_TILE_MISSING_WITH_LAND_IN_HANSEN'
                elif not np.any(mask==1):record['classification']='NO_CONFIRMED_LAND; WATER_OR_HANSEN_NODATA'
            if not record['within_SRTM_latitudinal_coverage']:record['classification']='SRTM_LATITUDINAL_COVERAGE_EDGE'
            gaps.append(record)
        save_json(REPORT/'stage1c_srtm_missing_tile_audit.json',gaps)
        save_json(STATE/'completion.json',{'status':'SOURCE_FILES_ACQUIRED_PENDING_SPATIAL_AGGREGATION' if all(r['status']=='VERIFIED' for r in results) else 'PARTIAL',
                  'verified_files':sum(r['status']=='VERIFIED' for r in results),'actual_bytes':sum(r.get('actual_bytes',0) for r in results),'results':results,'SRTM_gaps':gaps})

if __name__=='__main__':main()
