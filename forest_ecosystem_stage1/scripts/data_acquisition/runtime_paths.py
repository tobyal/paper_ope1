"""Resolve a historical path without editing immutable provenance or identities."""
from pathlib import Path, PurePosixPath
import json, os, re

def resolve_historical_path(value):
    raw=str(value).replace('\\','/')
    config=os.environ.get('FOREST_PATH_MAP')
    if not config:return Path(value)
    mappings=json.loads(Path(config).read_text(encoding='utf-8'))['mappings']
    for row in sorted(mappings,key=lambda r:len(r['source_prefix']),reverse=True):
        prefix=row['source_prefix'].replace('\\','/').rstrip('/')
        if raw.casefold()==prefix.casefold() or raw.casefold().startswith(prefix.casefold()+'/'):
            suffix=raw[len(prefix):].lstrip('/')
            if '..' in PurePosixPath(suffix).parts:raise ValueError('Historical path traversal rejected')
            target=Path(row['target_prefix']).resolve()
            out=(target/suffix).resolve()
            if not out.is_relative_to(target):raise ValueError('Mapped path escapes approved target')
            return out
    if re.match(r'^[A-Za-z]:/',raw) and os.name!='nt':
        raise ValueError('Unmapped historical Windows path: '+raw)
    return Path(value)
