"""Immutable local inventory; excludes deprecated D1 and all credentials/caches."""
from pathlib import Path
import hashlib, json, os, time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/metadata/server_migration'
SKIP = {'.git', '__pycache__', '.pytest_cache', '.venv', '.venv_round2a'}

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(8 * 1024**2), b''): h.update(b)
    return h.hexdigest()

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows, excluded, groups = [], [], {}
    for directory, dirs, files in os.walk(ROOT, followlinks=True):
        base = Path(directory)
        relbase = base.relative_to(ROOT)
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith('.venv')]
        if relbase.as_posix() in ['data/raw/forest_type', 'data/metadata/server_migration']:
            if relbase.as_posix() == 'data/raw/forest_type':
                excluded = [{'path': str(p.relative_to(ROOT)).replace('\\', '/'), 'bytes': p.stat().st_size}
                            for p in base.rglob('*') if p.is_file()]
            dirs[:] = []
            continue
        for name in sorted(files):
            p = base / name
            if name.endswith(('.pyc', '.lock', '.tmp', '.part')) or name in ['credentials', '.netrc', '.env']: continue
            rel = p.relative_to(ROOT).as_posix()
            size = p.stat().st_size
            row = {'relative_path': rel, 'bytes': size, 'sha256': sha(p), 'original_path': str(p),
                   'original_resolved_path': str(p.resolve())}
            rows.append(row)
            group = '/'.join(rel.split('/')[:3]) if rel.startswith('data/') else rel.split('/')[0]
            g = groups.setdefault(group, {'files': 0, 'bytes': 0})
            g['files'] += 1; g['bytes'] += size
            if len(rows) % 500 == 0: print('hashed', len(rows), flush=True)
    rows.sort(key=lambda r: (r['relative_path'].startswith('data/raw/'), r['relative_path']))
    report = {'local_root': str(ROOT), 'remote_root': '/mnt/sda/ubuntu/lkx/papers/paper_ope1_stage1c/forest_ecosystem_stage1',
              'files': len(rows), 'bytes': sum(r['bytes'] for r in rows), 'groups': groups,
              'excluded_legacy_files': len(excluded), 'excluded_legacy_bytes': sum(r['bytes'] for r in excluded),
              'excluded_legacy': excluded, 'local_acquisition_processes': 'none at migration inspection',
              'records': rows}
    (OUT/'inventory.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ['records','excluded_legacy']}, ensure_ascii=False), flush=True)

if __name__ == '__main__': main()
