"""Panel conditional association with fixed effects, support, and region shrinkage."""
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.preprocessing import SplineTransformer

from .common import OPENED, ROOT, provenance, save_json
from .ecology_stats import DEST as PANEL

DEST=ROOT/"runs/C03_D01_panel_associations"
EXPOSURE=["root_pct","weather_vpd","weather_temp","weather_precip"]
COLUMNS=["grid_id","block_2","region","space_reserved","development_fold","year","slot","cohort","forest","phase",
         "weather_temp","weather_vpd","weather_precip","root_pct","raw","anomaly","forest_area"]
GROWTH=["water_per_10pp","vpd_kpa","temp_per_5c","precip_per_10mm","water_x_vpd","water_x_temp"]


def load(metric,mode):
    data=[]
    for year in range(2003,2015):
        filename="individual.parquet" if mode=="individual" else "pair.parquet"
        p=PANEL/f"year={year}"/filename
        f=pd.read_parquet(p,columns=COLUMNS,filters=[("metric","==",metric),
                                                    ("cohort","==","individual"),("space_reserved","==",False)])
        data.append(f)
    a=pd.concat(data,ignore_index=True)
    big=a.dropna(subset=[*EXPOSURE,"raw","anomaly"])
    assert not big.duplicated(["grid_id","year","slot","forest"]).any()
    return big


def center(data):
    q=data[EXPOSURE].to_numpy(dtype=np.float64)
    mu=np.median(q,axis=0)
    bounds=np.quantile(q,[.05,.95],axis=0)
    return (q-mu)/[10,1,5,10],mu,bounds


def design(q,forest):
    w,v,t,p=q.T
    X=np.column_stack([w,v,t,p,w*v,w*t])
    if forest is not None:
        X=np.column_stack([X, X*forest[:,None]])
    return X


def absorb(A,groups,weight,tolerance=1e-7):
    B=np.copy(A)
    weights=[np.bincount(e,weight) for e in groups]
    for i in range(75):
        maximum=0.
        for code,sw in zip(groups,weights):
            for j in range(A.shape[1]):
                mu=np.bincount(code,weight*B[:,j],minlength=len(sw))/np.maximum(sw,1e-30)
                B[:,j]-=mu[code]
                maximum=max(maximum,float(np.max(np.abs(mu))))
        if maximum<tolerance:
            return B,i+1,maximum
    return B,75,maximum


def estimate(X,y,w,block,alpha=0):
    mass=X.T@(w[:,None]*X)
    cov=np.linalg.pinv(mass+np.eye(X.shape[1])*alpha,hermitian=True)
    beta=cov@(X.T@(w*y))
    resid=(y-X@beta)*w
    group=pd.factorize(block)[0]
    n_group=group.max()+1
    score=np.column_stack([np.bincount(group,resid*X[:,j],minlength=n_group) for j in range(X.shape[1])])
    middle=(score.T@score)*n_group/(n_group-1)
    sd=np.sqrt(np.maximum(0,np.diag(cov@middle@cov)))
    return beta,sd


def run():
    DEST.mkdir(parents=True,exist_ok=True)
    estimates=[];regional=[];curves=[]
    for metric in ("evi","gpp"):
        for mode in ("pair","individual"):
            source=load(metric,mode)
            q,mu,bounds=center(source)
            is_pf=None if mode=="pair" else source.forest.eq("planted").to_numpy(float)
            x=design(q,is_pf)
            terms=list(GROWTH)
            if mode=="individual":
                terms+=["plantation_x_"+j for j in GROWTH]
            id_=pd.factorize(pd.MultiIndex.from_frame(source[["grid_id","forest"]]))[0]
            dates=pd.factorize(pd.MultiIndex.from_frame(source[["year","slot"]]))[0]
            y=source.anomaly.to_numpy()
            grid_counts=np.bincount(id_)
            for type_ in ("equal_grid","common_area"):
                w=1/grid_counts[id_]
                if type_=="common_area":
                    w=w*source.forest_area.to_numpy()/1e6
                fitted,its,remain=absorb(np.column_stack([y,x]),[id_,dates],w)
                assert remain<1e-4,remain
                beta,se=estimate(fitted[:,1:],fitted[:,0],w,source.block_2.to_numpy())
                point=pd.DataFrame({"metric":metric,"cohort":mode,"weight":type_,"term":terms,"coefficient":beta,
                  "lo_95":beta-1.96*se,"hi_95":beta+1.96*se,"n":len(y),"grids":source.grid_id.nunique(),
                  "blocks":source.block_2.nunique(),"demeaning_iterations":its,
                  "unit":"EVI" if metric=="evi" else "kg C m-2 day-1"})
                estimates.append(point)
                if type_=="equal_grid" and mode=="pair":
                    # Penalize each regional deviation toward the common slope
                    # after the same first-stage absorbing transform.
                    for region,h in source.groupby("region",observed=True).indices.items():
                        obs=fitted[h];region_w=w[h];B=source.block_2.to_numpy()[h]
                        if len(np.unique(B))<3:
                            continue
                        m=obs[:,1:].T@(region_w[:,None]*obs[:,1:])
                        s=obs[:,1:].T@(region_w*obs[:,0])
                        penalty=.1*np.median(np.diag(m))
                        shrink=np.linalg.solve(m+penalty*np.eye(len(beta)),s+penalty*beta)
                        for term,pooled,common in zip(terms,shrink,beta):
                            regional.append({"metric":metric,"term":term,"region":region,"rows":len(h),
                                "blocks":len(np.unique(B)),"pseudo_precision":penalty,
                                "partially_pooled_coefficient":pooled,"global_coefficient":common})
            # Additive fixed-effect spline with a prespecified 4-knot basis.
            sp=SplineTransformer(n_knots=4,degree=3,include_bias=False,knots="quantile")
            nonlinear=sp.fit_transform(q)
            base=nonlinear.shape[1]
            if is_pf is not None:
                nonlinear=np.column_stack([nonlinear,nonlinear*is_pf[:,None]])
            w=1/grid_counts[id_]
            f,it,r=absorb(np.column_stack([y,nonlinear]),[id_,dates],w)
            assert r<1e-4,r
            beta,se=estimate(f[:,1:],f[:,0],w,source.block_2.to_numpy(),alpha=15)
            identity_kinds=["contrast"] if is_pf is None else ["natural","planted"]
            for kind in identity_kinds:
                for col,var in enumerate(EXPOSURE):
                    for level in np.linspace(bounds[0,col],bounds[1,col],21):
                        x0=np.zeros((2,4));x0[0,col]=(level-mu[col])/[10,1,5,10][col]
                        P=sp.transform(x0)
                        delta=P[0]-P[1]
                        if mode=="individual":
                            delta=np.r_[delta,delta*int(kind=="planted")]
                        curves.append({"metric":metric,"cohort":mode,"effect_for":kind,"exposure":var,"level":level,
                                       "reference":mu[col],"fitted_difference":np.dot(delta,beta),"n":len(y),
                                       "estimator":"fixed effects and penalized additive B-spline"})
            print("C03_D01_PANEL_FIT",metric,mode,len(y),flush=True)
    pd.concat(estimates,ignore_index=True).to_csv(DEST/"fixed_effects.csv",index=False)
    pd.DataFrame(regional).to_csv(DEST/"regional_partial_pooling.csv",index=False)
    pd.DataFrame(curves).to_csv(ROOT/"tables/response_curves.csv",index=False)
    save_json(DEST/"receipt.json",{"status":"PASS","rows":sum(len(x) for x in estimates),
        "curves":len(curves),"scope":"Retrospective paired-slot and group-within-time panel, 2003–2014 discovery blocks. Event analyses and held-out stability are separate.",
        "intervals":"Spatial 2° cluster sandwich for fixed effect coefficients.",
        "provenance":provenance([Path(__file__)])})


if __name__=="__main__":
    run()
