"""Numerical data-quality summaries only; no ecological anomaly analysis."""
import json,collections
import numpy as np,pandas as pd
from common import *
from forest_spatial_index import OUT

def run():
    rows=[]
    regions=json.loads((META/'pilot_regions.json').read_text())['regions']
    for region in regions:
        paths=list((OUT/'era5_daily').glob(f'year=*/{region["region_id"]}.parquet'));f=pd.concat([pd.read_parquet(p) for p in paths],ignore_index=True)
        for band in REGISTRY['D2']['bands']:
            a=f[band];unit='K' if 'temperature' in band else 'm3/m3' if 'soil_water' in band else 'm' if 'precipitation' in band else 'J/m2'
            rows.append(dict(region=region['region_id'],variable=band,units=unit,rows=len(f),missing=int(a.isna().sum()),nonfinite_nonnull=int((a.notna()&~np.isfinite(a)).sum()),minimum=float(a.min()),maximum=float(a.max()),negative_values=int((a<0).sum()),values_modified=False))
    pd.DataFrame(rows).to_csv(REPORT/'era5_original_variable_quality.csv',index=False)
    with process_lock(META/'.processing-export.lock'):
        manifest={r['processing_id']:r for r in map(json.loads,(META/'processing_manifest.jsonl').read_text(encoding='utf-8').splitlines()) if r['state']=='VERIFIED'}
        source=list(map(json.loads,(META/'source_provenance.jsonl').read_text(encoding='utf-8').splitlines()))
    qa=[];seen=set()
    for entry in source:
        job=manifest[entry['processing_id']]
        if job['dataset'] not in ['D3','D4']:continue
        for item in entry['provenance'].get('items',[]):
            key=(job['dataset'],job['region'],item['item'])
            assert key not in seen;seen.add(key)
            qa.append(dict(dataset=job['dataset'],region=job['region'],year=job['year'],date=job['signature']['date'],source_item=item['item'],**item['quality_control']))
    frame=pd.DataFrame(qa);frame.to_csv(REPORT/'native_pixel_quality_counts.csv',index=False)
    numeric=[c for c in frame if c not in ['dataset','region','year','date','source_item']]
    frame.groupby(['dataset','region'])[numeric].sum(min_count=1).reset_index().to_csv(REPORT/'native_pixel_quality_summary.csv',index=False)
    negative=sum(r['negative_values'] for r in rows if r['variable'].endswith('_sum'))
    text=f'''# 原生变量质量审计\n\n更新：{now()}。这里只核查数值与 QA，不识别生态异常。\n\nERA5 原始七变量逐区记录数、缺测、极值及负值数量见 era5_original_variable_quality.csv。累计型变量共 {negative} 个负值记录，全部按源保留，未裁零或擅自纠正。发布方说明 GRIB 打包可能导致降水/累计量出现负值或偏高值；这些值需在后续用途确定后单独制定处理规则：[GEE ERA5-Land 说明](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR)。\n\nMODIS 每个实际读取窗口的原生像元总数、各拒绝原因及最终有效数在 native_pixel_quality_counts.csv，分区汇总在 native_pixel_quality_summary.csv。拒绝原因可以重叠，不能相加当作总拒绝像元。窗口像元计数包含森林目标之外的周边像元；森林面积有效率另见 aggregation_quality_statistics.csv。EVI 越过 -1/+1 的有限值仅记录，不裁切。\n'''
    (REPORT/'native_variable_quality_report.md').write_text(text,encoding='utf-8')
    print(json.dumps(dict(era5_rows=sum(r['rows'] for r in rows[::7]),flow_negative_records=negative,modis_source_windows=len(frame))))

if __name__=='__main__':run()
