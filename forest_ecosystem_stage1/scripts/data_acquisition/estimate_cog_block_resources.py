"""Pilot COG IFD metadata + conservative national block planning; no image read.

This is a scenario forecast, not nationwide source validation or authorization.
Only the two approved pilot tiles are accessed, four predeclared seasons.
"""
import json,struct,math,collections
import numpy as np,pandas as pd
from pyproj import Transformer
from common import *
from download_stac import signed_url,ASSETS
from stream_stac import get_window

class HeaderReader:
    def __init__(self,href):self.href=href;self.blocks={};self.network=0;self.full=None;self.etag=None
    def read(self,offset,length):
        size=16384;data=[];end=offset+length
        for start in range(offset//size*size,(end-1)//size*size+1,size):
            if start not in self.blocks:
                response=request('GET',signed_url(self.href),headers={'Range':f'bytes={start}-{start+size-1}','Accept-Encoding':'identity'});response.raise_for_status()
                if response.status_code!=206:raise ValueError('Source header Range unsupported')
                self.blocks[start]=response.content;self.network+=len(response.content);self.full=int(response.headers['Content-Range'].split('/')[-1]);self.etag=response.headers.get('ETag');response.close()
            data.append(self.blocks[start][max(offset-start,0):min(end-start,size)])
        out=b''.join(data)
        if len(out)!=length:raise ValueError('Incomplete TIFF header range')
        return out
    def tags(self):
        h=self.read(0,16);order={b'II':'<',b'MM':'>'}[h[:2]];magic=struct.unpack(order+'H',h[2:4])[0]
        if magic==42:offset=struct.unpack(order+'I',h[4:8])[0];countfmt='H';entry=12;inline=4;countbytes=2
        elif magic==43:
            if struct.unpack(order+'H',h[4:6])[0]!=8:raise ValueError('Unsupported BigTIFF offsets')
            offset=struct.unpack(order+'Q',h[8:16])[0];countfmt='Q';entry=20;inline=8;countbytes=8
        else:raise ValueError('Not TIFF')
        count=struct.unpack(order+countfmt,self.read(offset,countbytes))[0]
        if count>200:raise ValueError('Unreasonable IFD size')
        raw=self.read(offset+countbytes,count*entry);wanted={256,257,259,277,322,323,325};result={}
        for i in range(count):
            b=raw[i*entry:(i+1)*entry];tag,typ=struct.unpack(order+'HH',b[:4])
            if tag not in wanted:continue
            n=struct.unpack(order+('I' if inline==4 else 'Q'),b[4:4+inline])[0];value=b[4+inline:4+inline*2]
            dtype={3:'u2',4:'u4',16:'u8'}[typ];bytes_n=n*np.dtype(dtype).itemsize
            if bytes_n>1000000:raise ValueError('Unexpected metadata array size')
            values=value[:bytes_n] if bytes_n<=inline else self.read(struct.unpack(order+('I' if inline==4 else 'Q'),value)[0],bytes_n)
            result[tag]=np.frombuffer(values,dtype=order+dtype)
        return result

def candidate_blocks(blockheight,blockwidth):
    candidate=pd.read_parquet(META/'forest_candidate_grid.parquet')
    tr=Transformer.from_crs('EPSG:4326','+proj=sinu +a=6371007.181 +b=6371007.181 +lon_0=0 +units=m',always_xy=True)
    xx=[];yy=[]
    # Dense perimeter bounds, rounded outward in native pixel coordinates.
    for u in np.linspace(-.05,.05,9):
        for dx,dy in [(u,-.05),(u,.05),(-.05,u),(.05,u)]:
            x,y=tr.transform(candidate.longitude.to_numpy()+dx,candidate.latitude.to_numpy()+dy);xx.append(x);yy.append(y)
    resolution=463.3127165279165
    c0=np.floor((np.min(xx,axis=0)+20015109.354)/resolution).astype(int);c1=np.ceil((np.max(xx,axis=0)+20015109.354)/resolution).astype(int)
    r0=np.floor((10007554.677-np.max(yy,axis=0))/resolution).astype(int);r1=np.ceil((10007554.677-np.min(yy,axis=0))/resolution).astype(int)
    blocks=set()
    for a,b,c,d in zip(c0,c1,r0,r1):
        for h in range(a//2400,(b-1)//2400+1):
            for v in range(c//2400,(d-1)//2400+1):
                for bc in range(max(0,a-h*2400)//blockwidth,(min(2400,b-h*2400)-1)//blockwidth+1):
                    for br in range(max(0,c-v*2400)//blockheight,(min(2400,d-v*2400)-1)//blockheight+1):blocks.add((h,v,br,bc))
    return blocks

def run():
    regions=json.loads((META/'pilot_regions.json').read_text())['regions'];rows=[]
    for ds in ['D3','D4']:
        for region in regions:
            rel=Path('stac_continuous')/ds/region['region_id']/'2018.json';path=META/rel
            if not path.exists():path=META/'planning_catalog'/rel
            items=json.loads(path.read_text())['features']
            for date in ['2018-01-01','2018-04-07','2018-07-12','2018-10-16']:
                for item in [x for x in items if x['properties']['start_datetime'][:10]==date]:
                    try:win=get_window(item,region['bbox'])
                    except ValueError:continue
                    for asset in ASSETS[ds]:
                        cache=META/'cog_header_planning'/f'{item["id"]}_{asset}.json'
                        if cache.exists():rows.append(json.loads(cache.read_text()));continue
                        reader=HeaderReader(item['assets'][asset]['href']);tags=reader.tags();width,height=int(tags[256][0]),int(tags[257][0]);bw,bh=int(tags[322][0]),int(tags[323][0]);counts=tags[325]
                        assert (height,width)==tuple(item['properties']['proj:shape']) and len(counts)==math.ceil(width/bw)*math.ceil(height/bh)
                        blocks=[br*math.ceil(width/bw)+bc for br in range(int(win.row_off)//bh,int(win.row_off+win.height-1)//bh+1) for bc in range(int(win.col_off)//bw,int(win.col_off+win.width-1)//bw+1)]
                        rec=dict(dataset=ds,region=region['region_id'],date=date,item=item['id'],asset=asset,width=width,height=height,block_width=bw,block_height=bh,native_blocks=len(counts),pilot_intersecting_blocks=len(blocks),pilot_compressed_block_bytes=int(counts[blocks].sum()),pilot_mean_compressed_block_bytes=float(counts[blocks].mean()),all_tile_mean_compressed_block_bytes=float(counts.mean()),source_file_bytes=reader.full,source_etag=reader.etag,metadata_network_payload_bytes=reader.network,source_url=item['assets'][asset]['href'],header_only=True,pixel_imagery_downloaded=False)
                        save_json(cache,rec);rows.append(rec)
                    log('COG_HEADER_PLANNING',dataset=ds,region=region['region_id'],date=date)
    frame=pd.DataFrame(rows);frame.to_csv(REPORT/'cog_block_header_measurements.csv',index=False);est=[]
    for ds in ['D3','D4']:
        lower=upper=0;layout_counts={}
        for asset,group in frame[frame.dataset==ds].groupby('asset'):
            if group[['block_height','block_width']].drop_duplicates().shape[0]!=1:raise ValueError('Source block layouts vary; stratify plan before forecast')
            bh,bw=group[['block_height','block_width']].iloc[0].astype(int);blocks=candidate_blocks(bh,bw);n=len(blocks);layout_counts[asset]=n
            lower+=n*828*group.all_tile_mean_compressed_block_bytes.min();upper+=n*828*group.all_tile_mean_compressed_block_bytes.max()
        est.append(dict(dataset=ds,forecast_compressed_payload_gib_low=lower/1024**3,forecast_compressed_payload_gib_high=upper/1024**3,unique_native_blocks_per_date_by_asset=layout_counts,steps=828,forecast_basis='two approved pilot tiles, four predeclared seasons; per-asset empirical tile mean range; no statistical confidence claim',omitted='headers, control traffic, retries, upstream change; geography outside two pilot tiles unvalidated'))
    save_json(REPORT/'national_cog_block_resource_scenarios.json',dict(utc=now(),scenarios=est,metadata_probe_payload_bytes=int(frame.metadata_network_payload_bytes.sum()),national_pixel_data_acquired=False,national_execution_authorized=False))
    print(json.dumps(est))

if __name__=='__main__':run()
