"""Bind a common-support checkpoint to both verified native input identities."""
import json,hashlib
from common import META,REGISTRY

def expected_inputs(db,sig):
    from stream_stac import get_window
    region=next(r for r in json.loads((META/'pilot_regions.json').read_text(encoding='utf-8'))['regions'] if r['region_id']==sig['region'])
    bindings={}
    for dataset in ['D3','D4']:
        candidates=[]
        for key,signature,payload,sha,provenance in db.execute("SELECT id,signature,payload,sha,provenance FROM jobs WHERE state='VERIFIED' AND dataset=? AND region=? AND year=?",(dataset,sig['region'],sig['year'])):
            source_sig=json.loads(signature)
            if source_sig['date']==sig['date']:candidates.append((key,source_sig,payload,sha,json.loads(provenance)))
        if len(candidates)!=1:raise ValueError('Paired checkpoint requires one verified input per product/date')
        key,source_sig,payload,sha,provenance=candidates[0]
        if hashlib.sha256(payload).hexdigest()!=sha:raise ValueError('Paired input checkpoint hash mismatch')
        if source_sig['product']!=REGISTRY[dataset]['collection']:raise ValueError('Paired input product changed')
        for field in ['grid_version','grids','forest_map_year','forest_map_sha256','qa_sha256','area_method','code_version']:
            if source_sig[field]!=sig[field]:raise ValueError('Paired input identity changed: '+field)
        catalog=json.loads((META/'stac_continuous'/dataset/sig['region']/f"{sig['year']}.json").read_text(encoding='utf-8'))
        sources=[]
        for item in catalog['features']:
            if item['properties']['start_datetime'][:10]!=sig['date']:continue
            try:window=get_window(item,region['bbox'])
            except ValueError:continue
            sources.append(dict(item=item['id'],window=list(window.flatten())))
            evidence=next((p for p in provenance['items'] if p['item']==item['id']),None)
            if evidence is None:raise ValueError('Paired input source batch changed')
            for asset in evidence['assets']:
                if asset['source_native_affine']!=item['properties']['proj:transform']:raise ValueError('Paired input source geometry changed')
        canonical=lambda values:sorted(values,key=lambda row:row['item'])
        if canonical(sources)!=canonical(source_sig['sources']):raise ValueError('Paired input source/window catalogue changed')
        bindings[dataset]=dict(processing_id=key,payload_sha256=sha,sources=canonical(sources))
    return bindings
