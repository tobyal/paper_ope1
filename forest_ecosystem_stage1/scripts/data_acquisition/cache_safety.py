"""Only newly owned, reproducible, fully verified temporary files may be removed."""
from pathlib import Path
import json
from common import ROOT,hash_file

def cleanup_temporary(path,output,output_sha256,cache_root=None):
    root=Path(cache_root or ROOT/'data/cache/stac_windows').resolve();target=Path(path).resolve();output=Path(output).resolve()
    if target==root or root not in target.parents:raise ValueError('Cleanup target is outside the owned temporary cache')
    marker=target.with_suffix(target.suffix+'.temporary.json')
    if not marker.exists():raise ValueError('No temporary ownership marker')
    meta=json.loads(marker.read_text())
    if meta.get('owner')!='stage1b_revised' or not meta.get('reproducible_source') or not meta.get('aggregation_verified'):raise ValueError('Temporary input is not safe to remove')
    if not output.exists() or hash_file(output)!=output_sha256:raise ValueError('Verified structured output missing or changed')
    if not target.is_file():raise ValueError('Only individual temporary files can be removed')
    target.unlink();marker.unlink()
