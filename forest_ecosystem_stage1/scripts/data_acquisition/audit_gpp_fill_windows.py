"""Local source evidence for the 2014 GPP quality gap; no ecological inference."""
import json,sqlite3
import numpy as np,pandas as pd,rasterio
from common import *
from forest_spatial_index import OUT

def run():
    review=json.loads((REPORT/'gpp_production_version_review.json').read_text(encoding='utf-8'));examples=[]
    for example in review['real_native_comparisons']:
        record=example['records'][-1];assets={}
        for asset in ['Gpp_500m','Psn_QC_500m']:
            provenance=next(p for p in record['assets'] if p['source_asset']==asset)
            path=RAW/'representative_samples'/provenance['window_key']/(asset+'.tif')
            with rasterio.open(path) as src:
                a=src.read(1);nodata=src.nodata
            values,counts=np.unique(a,return_counts=True)
            assets[asset]=dict(path=str(path),sha256=hash_file(path),native_nodata=nodata,histogram={str(v):int(n) for v,n in zip(values,counts)},pixels=int(a.size))
        examples.append(dict(region=example['region'],date=example['date'],selected_source_item=record['item'],assets=assets))
    c=sqlite3.connect(OUT/'quality_control/processing.sqlite');dates=[]
    for region,signature,provenance in c.execute("SELECT region,signature,provenance FROM jobs WHERE dataset='D4' AND year=2014 AND state='VERIFIED'"):
        sig=json.loads(signature);prov=json.loads(provenance);qc=[p['quality_control'] for p in prov['items']]
        dates.append(dict(region=region,date=sig['date'],total_native_window_pixels=sum(p['total_pixels'] for p in qc),range_rejected=sum(p['range_rejected'] for p in qc),qa_rejected=sum(p['qa_rejected'] for p in qc),valid_native_pixels=sum(p['valid_pixels'] for p in qc)))
    frame=pd.DataFrame(dates).sort_values(['region','date']);frame.to_csv(REPORT/'gpp_2014_native_quality_calendar.csv',index=False)
    summary=frame.groupby('region').agg(processed_dates=('date','size'),zero_valid_native_dates=('valid_native_pixels',lambda x:int((x==0).sum()))).reset_index()
    save_json(REPORT/'gpp_2014_fill_window_evidence.json',dict(utc=now(),representative_windows=examples,calendar_summary=summary.to_dict('records'),qa_changed=False,source_reread=False,cause='not established; no cloud/ecological/physiological attribution'))
    text='# 2014 GPP 原生质量缺口\n\n本地复核两地区 2014-01-01、2014-07-12 的四个已保留窗口：Psn_QC_500m 全部为原生 NoData=255。原始 GPP 整数直方图、QA 直方图、源 Item 和文件 SHA 完整保存于 gpp_2014_fill_window_evidence.json。生产批次审查已确认这些代表窗口的新旧批次原始数组相同；不能由此推断全国或其他日期相同。\n\n'
    for row in summary.to_dict('records'):text+=f'- {row["region"]}：2014 年 {row["processed_dates"]} 期读取完成，其中 {row["zero_valid_native_dates"]} 期的整个读取窗口没有通过现行 QA 的像元。\n'
    text+='\n完整期次质量计数见 gpp_2014_native_quality_calendar.csv。全窗口零有效像元还不同于某森林分组零有效面积，后者另见逐格质量表。只有上述四个保留窗口被直接证明 QA 全部为 255，不把该原因未经核验地推广到其他日期。\n\n这些日期保留缺测均值及零有效面积，没有将缺测填为零 GPP，没有放宽 QA。处理日历完整不等于每期具有可用科学观测。缺口原因尚未确定，不归因为云、干旱、生产力下降或其他生态过程。\n'
    (REPORT/'gpp_2014_source_quality_note.md').write_text(text,encoding='utf-8');print(summary.to_string(index=False))

if __name__=='__main__':run()
