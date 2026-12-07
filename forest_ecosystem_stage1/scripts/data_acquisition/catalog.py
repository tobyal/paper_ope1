"""Current file catalog; original historical proof identifiers remain intact."""
from common import *

def proofs(active_only=True):
    result=[]
    for sidecar in RAW.rglob('*.verified.json'):
        item=json.loads(sidecar.read_text(encoding='utf-8'));key=effective_dataset(item)
        if active_only and key not in active_registry():continue
        path=resolve_historical_path(item['path'])
        if not path.exists() or path.stat().st_size!=item.get('actual_bytes'):continue
        if item.get('status') not in ['SAMPLE_VERIFIED','CONTINUOUS_PILOT_VERIFIED','COMPLETE_VERIFIED']:continue
        result.append({**item,'original_dataset_id':item['dataset'],'dataset':key,'dataset_id':key})
    return result
