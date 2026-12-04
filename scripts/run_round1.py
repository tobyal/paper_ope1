"""Execute both modes independently, keep explicit real blockers, then tests."""
import os,subprocess,sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT)
for config in ['smoke','real_pilot']:
    p=subprocess.run([sys.executable,'-m','ecofm.cli','run','--config',f'configs/{config}.yaml','--resume'])
    print(f'RUN {config}: actual_exit_code={p.returncode}',flush=True)
    if config=='real_pilot' and p.returncode==0:
        root=Path((ROOT/'reports/latest_real.txt').read_text())
        m=json.loads((root/'manifest.json').read_text())
        if m.get('spatial_protocol',{}).get('status')=='PASS':
            subprocess.run([sys.executable,'-m','ecofm.cli','run','--config','configs/real_spatial.yaml','--resume'])
subprocess.run([sys.executable,'-m','pytest','-q','--junitxml=reports/pytest_results.xml'])
