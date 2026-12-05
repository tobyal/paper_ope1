"""Plot active CVP forest-grid planning and selected regions; no ecological results."""
from pathlib import Path
import json
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
ROOT=Path(__file__).resolve().parents[2]
def run():
    p=ROOT/'data/metadata/forest_candidate_grid.parquet'
    if not p.exists():raise RuntimeError('Build active CVP forest candidate grid before plotting; deprecated D1 footprints are not used')
    grid=pd.read_parquet(p);unique=grid.drop_duplicates(['grid_col','grid_row'])
    fig,ax=plt.subplots(figsize=(10,7));ax.scatter(unique.longitude,unique.latitude,s=.4,color='#5c9272',rasterized=True,label='Conservative historical CVP acquisition candidates')
    path=ROOT/'data/metadata/pilot_regions.json'
    if path.exists():
        for region in json.loads(path.read_text(encoding='utf-8'))['regions']:
            w,s,e,n=region['bbox'];ax.add_patch(Rectangle((w,s),e-w,n-s,fill=False,color='#bc3b35',linewidth=1.5));ax.annotate(region['region_id'],((w+e)/2,(s+n)/2),xytext=(5,5),textcoords='offset points',fontsize=9)
    ax.set(xlabel='Longitude (degrees E)',ylabel='Latitude (degrees N)',title='Stage 1B: CVP-based acquisition planning');ax.grid(alpha=.2);ax.legend();fig.tight_layout();fig.savefig(ROOT/'reports/pilot_spatial_coverage.png',dpi=180);plt.close(fig)
if __name__=='__main__':run()
