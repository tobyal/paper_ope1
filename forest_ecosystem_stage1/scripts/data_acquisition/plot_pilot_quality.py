"""Static audit figures; color shows data availability, never ecosystem response."""
import json,datetime as dt
from pathlib import Path
import numpy as np,pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'data/processed/stage1b';REPORT=ROOT/'reports'

def run():
    fig,axes=plt.subplots(4,2,figsize=(14,12),sharex=True,sharey=True,constrained_layout=True)
    years=list(range(2003,2021));cmap=plt.colormaps['viridis'].copy();cmap.set_bad('#d9d9d9')
    for col,region in enumerate(['southeast','northeast']):
        for row,(dataset,prefix,kind) in enumerate([('evi_8day','evi','natural'),('evi_8day','evi','planted'),('gpp_8day','gpp','natural'),('gpp_8day','gpp','planted')]):
            paths=list((OUT/dataset).glob(f'year=*/{region}.parquet'));f=pd.concat([pd.read_parquet(p) for p in paths],ignore_index=True);f=f[f.forest_type==kind]
            g=f.groupby('date')[[prefix+'_valid_area_m2',prefix+'_target_area_m2']].sum();ratio=g[prefix+'_valid_area_m2']/g[prefix+'_target_area_m2'];matrix=np.full((18,46),np.nan)
            for date,value in ratio.items():
                d=dt.date.fromisoformat(date);matrix[d.year-2003,(d.timetuple().tm_yday-1)//8]=value
            ax=axes[row,col];im=ax.imshow(matrix,vmin=0,vmax=1,aspect='auto',origin='upper',cmap=cmap,interpolation='nearest');ax.set_title(f'{region.title()} | {prefix.upper()} | {kind} forest',fontsize=11)
            ax.set_yticks(range(0,18,2),years[::2]);ax.set_xticks([0,8,16,24,32,40,45],['001','065','129','193','257','321','361']);ax.tick_params(labelsize=9)
            if col==0:ax.set_ylabel('Composite start year')
            if row==3:ax.set_xlabel('Composite start day of year')
    fig.colorbar(im,ax=axes.ravel().tolist(),label='QA-valid forest area / mapped target forest area',shrink=.8,pad=.02)
    fig.suptitle('Pilot observation quality: native QA and geographic forest aggregation',fontsize=15)
    fig.supxlabel('Grey: processing absent or no mapped target area. Zero is retained as zero valid area.\nCVP identity is a lagged 1 km snapshot; this is a data-quality figure, not an ecological response analysis.',fontsize=10)
    fig.savefig(REPORT/'pilot_valid_area_calendar.png',dpi=170);plt.close(fig)

if __name__=='__main__':run()
