"""Plot observed file footprints using existing base-Python matplotlib; no raster resampling."""
from pathlib import Path
import csv,json,math
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle,Polygon,Patch
from matplotlib.collections import PatchCollection

ROOT=Path(__file__).resolve().parents[2];RAW=ROOT/'data/raw';META=ROOT/'data/metadata';REPORT=ROOT/'reports'
COLORS={'D2':'#1765a9','D3/D4/D8':'#c23c39','D6':'#23845b','D7':'#de9126','D9':'#8564aa'}


def polygon(folder,modis=False,asset=None):
    candidates=sorted((RAW/folder).rglob('*.verified.json'))
    if asset:candidates=[p for p in candidates if json.loads(p.read_text(encoding='utf-8')).get('source_asset')==asset]
    proof=json.loads(candidates[0].read_text(encoding='utf-8'))
    w,s,e,n=proof['raster']['bounds'];points=[(w,s),(e,s),(e,n),(w,n),(w,s)]
    if modis:
        radius=6371007.181
        points=[(math.degrees(x/(radius*math.cos(y/radius))),math.degrees(y/radius)) for x,y in points]
    return points


def run():
    with (META/'D1_2020_native_tile_inventory.csv').open(encoding='utf-8') as stream:tiles=list(csv.DictReader(stream))
    shapes={'D2':polygon('era5_land'),'D3/D4/D8':polygon('modis_gpp',True,'Gpp_500m'),'D6':polygon('modis_landcover',True),'D7':polygon('srtm'),'D9':polygon('hansen')}
    fig,(national,local)=plt.subplots(1,2,figsize=(12,6.8),gridspec_kw={'width_ratios':[1.35,1]})
    for ax in [national,local]:
        rectangles=[Rectangle((float(t['west']),float(t['south'])),float(t['east'])-float(t['west']),float(t['north'])-float(t['south'])) for t in tiles]
        ax.add_collection(PatchCollection(rectangles,facecolor='#dce1e7',edgecolor='#bfc7d1',linewidth=.1,zorder=1))
        for name,points in shapes.items():ax.add_patch(Polygon(points,closed=True,fill=False,edgecolor=COLORS[name],linewidth=1.7,zorder=4))
        ax.grid(alpha=.2);ax.set_xlabel('Longitude (degrees E)');ax.set_ylabel('Latitude (degrees N)');ax.set_aspect(1/math.cos(math.radians(28.6)))
    envelope=json.loads((META/'region_planning_revision.json').read_text(encoding='utf-8'))['current_envelope'];w,s,e,n=envelope
    national.add_patch(Rectangle((w,s),e-w,n-s,fill=False,color='#66717d',linestyle='--',linewidth=1))
    national.set(xlim=(70,140),ylim=(0,58),title='Published D1 tile footprints and pilot locations')
    national.plot(118.8,28.6,'o',color=COLORS['D3/D4/D8'],markersize=4,zorder=5)
    local.set(xlim=(117.8,119.6),ylim=(27.8,29.5),title='Native pilot windows near 118.8 E, 28.6 N')
    local.set_xticks([118.0,118.5,119.0,119.5])
    handles=[Patch(facecolor='#dce1e7',edgecolor='#bfc7d1',label='D1 2020 published tile footprints')]+[Patch(facecolor='none',edgecolor=color,label=key+' pilot footprint') for key,color in COLORS.items()]
    fig.legend(handles=handles,loc='lower center',bbox_to_anchor=(.5,.055),ncol=3,frameon=False,fontsize=9)
    fig.suptitle('Stage 1: observed acquisition coverage',fontsize=15,y=.97)
    fig.text(.5,.025,'Footprints are not a national boundary or PF/NF mask. Dashed line: conservative planning envelope. SIF source files cover the global grid.',ha='center',fontsize=8,color='#485364')
    fig.subplots_adjust(top=.88,bottom=.23,wspace=.3)
    fig.savefig(REPORT/'pilot_spatial_coverage.png',dpi=180,facecolor='white');plt.close(fig)
    (REPORT/'pilot_spatial_coverage_provenance.json').write_text(json.dumps({'source':'observed raster headers and D1 tile inventory','source_tiles':len(tiles),'pilot_geometries':shapes,'planning_envelope':envelope,'no_raster_resampling':True,'not_a_forest_mask':True,'matplotlib_version':matplotlib.__version__},indent=2),encoding='utf-8')
    print('Saved pilot_spatial_coverage.png from real file footprints')


if __name__=='__main__':run()
