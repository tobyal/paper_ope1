"""Stop maintenance tools from silently modifying an accepted frozen version."""
import json
from common import META

def require_unfrozen():
    path=META/'final_dataset_v1/dataset_version.json'
    if path.exists() and json.loads(path.read_text()).get('frozen'):
        raise RuntimeError('Frozen Stage 1C version is immutable; an explicit new version is required')
