"""Area-weight native values, never average reflectances before EVI."""
import numpy as np,pandas as pd

def aggregate(values,valid,weights,targets,prefix,doy=None):
    values=values.ravel();valid=valid.ravel();rows=[]
    for target in targets:
        group=weights[(weights.grid_id==target['grid_id'])&(weights.forest_type==target['forest_type'])]
        pix=group.pixel_index.to_numpy(int);w=group.area_m2.to_numpy(float);good=valid[pix]
        x=values[pix[good]];a=w[good];sw=float(a.sum());sx=float(np.dot(a,x));sx2=float(np.dot(a,x*x));mu=sx/sw if sw else np.nan
        count=int(np.unique(pix[good]).size);target_area=target['target_area_m2']
        row={k:v for k,v in target.items() if k!='target_area_m2'}
        row.update({prefix+'_weighted_mean':mu,prefix+'_weighted_std':float(np.sqrt(max(0,sx2/sw-mu*mu))) if sw else np.nan,prefix+'_valid_pixel_count':count,prefix+'_valid_area_m2':sw,prefix+'_target_area_m2':target_area,prefix+'_valid_area_fraction':sw/target_area if target_area else np.nan,'qa_rejected_pixel_count':int(np.unique(pix[~good]).size),'weighted_sum':sx,'weight_sum':sw,'weighted_sum_of_squares':sx2,'source_supported_area_m2':float(w.sum()),'sufficient_valid_forest_area':bool(target_area>0 and sw/target_area>=.5)})
        if sw>target_area*(1+1e-6):raise ValueError('Valid area exceeds forest target area')
        if doy is not None:
            d=doy.ravel()[pix[good]]
            row.update(evi_observation_doy_min=int(d.min()) if sw else None,evi_observation_doy_max=int(d.max()) if sw else None,evi_observation_doy_mean=float(np.dot(a,d)/sw) if sw else np.nan)
        rows.append(row)
    return pd.DataFrame(rows)

def targets_from_attributes(attrs):
    rows=[]
    for a in attrs.to_dict('records'):
        for kind in ['natural','planted']:
            rows.append(dict(grid_id=a['grid_id'],forest_type=kind,forest_map_year=a['forest_map_year'],target_area_m2=a[kind+'_mapped_area']))
    return rows
