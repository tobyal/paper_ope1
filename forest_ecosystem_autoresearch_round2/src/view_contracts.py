"""Versioned data contracts and immutable index for the data views."""
import argparse
import subprocess
import sys
from pathlib import Path

import pyarrow.parquet as pq
import yaml

from .common import CFG, CONFIG_PATH, DERIVED, META, OPENED, ROOT, provenance, read_json, save_json, sha, verify_frozen

CONTRACTS={
    "V1_HYDRO":{
        "key":["grid_id","year (partition)","pentad"],"file_glob":"year=*/pentads.parquet",
        "calendar":"Actual half-open pentad; leap/short final pentad preserved.",
        "identity":"One hydrological grid, regardless of forest type.",
        "units":{"rootzone":"m3 m-3","layer1":"m3 m-3","layer2":"m3 m-3","layer3":"m3 m-3",
                 "shallow_0_28cm":"m3 m-3","temperature_c":"deg C","vpd_kpa":"kPa",
                 "precipitation_mm":"mm per pentad","radiation_mj":"MJ m-2 per pentad","dewpoint_k":"K"},
        "producer":["src/hydro.py"], "source":["hydrology_pentad"]},
    "V2_EVENT":{
        "key":["hydro_event_id","forest_type","metric","definition"],"file_glob":"definition=*/year=*/events.parquet",
        "calendar":"Three hydrology anchors and nominal windows at native ecological support. Windows encoded in columns.",
        "identity":"Separate mapped forest groups with a shared hydrological event key. 2015–2016 sealed.",
        "units":{"evi":"unitless EVI","gpp":"kg C m-2 day-1","gpp_integral":"kg C m-2 of supported days"},
        "producer":["src/event_view.py","src/events.py","src/sequence_data.py"], "source":["V1_HYDRO","V3_PANEL","old event ledger"]},
    "V3_PANEL":{
        "key":["grid_id","forest_type","year","slot"],"file_glob":"year=*/panel.parquet",
        "calendar":"Native composite; distinct real EVI and GPP support end, no daily ecological expansion.",
        "identity":"Most recent strictly prior forest map. Eligibility and period-boundary checks apply.",
        "units":{"individual_evi":"unitless EVI","individual_gpp":"kg C m-2 day-1","target_area_m2":"m2"},
        "producer":["src/panel.py","src/common.py","src/hydro.py"],
        "source":["ecological_timeseries","forest_annual_attributes","disturbance_history","V1_HYDRO"]},
    "V4_PAIR":{
        "key":["grid_id","year","slot"],"file_glob":"year=*/pairs.parquet",
        "calendar":"Same native composite key and end fields; EVI observation-day ranges remain explicit.",
        "identity":"Natural and planted eligible groups in same grid.",
        "units":{"individual_evi_pf_minus_nf":"unitless EVI","individual_gpp_pf_minus_nf":"kg C m-2 day-1"},
        "producer":["src/panel.py","src/common.py"],"source":["V3_PANEL"]},
}


def inspect(key,spec):
    files=sorted((DERIVED/key).glob(spec["file_glob"]))
    if not files:
        return None
    dest=ROOT/"runs/P3/schema_units_keys"
    parts=[]
    columns=None
    for f in files:
        table=pq.ParquetFile(f)
        schema=dict(zip(table.schema_arrow.names,[str(field.type) for field in table.schema_arrow]))
        required=set(spec["key"])-{"year (partition)"}
        assert required.issubset(schema), (key,required-set(schema))
        if key!="V1_HYDRO":
            yr=int(f.parent.name.split("=")[1])
            assert yr in OPENED
        if columns is None:
            columns=schema
        assert schema==columns or key=="V2_EVENT", f
        parts.append({"path":str(f.relative_to(ROOT)),"rows":table.metadata.num_rows,"bytes":f.stat().st_size})
    producer={p:sha(ROOT/p) for p in spec["producer"]}
    identity={"dataset":sha(META/"dataset_version.json"),"protocol":sha(CONFIG_PATH),
              "registrations":sha(ROOT/"experiment_matrix.yaml"),
              "development_registry":sha(DERIVED/"split_registry.parquet"),"producer":producer}
    identity_file=dest/(key+"_identity.json")
    save_json(identity_file,identity)
    schema={"view":key,**spec,"arrow_columns_first_partition":columns,"rows":sum(p["rows"] for p in parts),
            "view_identity_sha256":sha(identity_file),"partitions":parts}
    save_json(dest/(key+"_schema.json"),schema)
    return schema


def main():
    verify_frozen()
    data=[]
    for k,s in CONTRACTS.items():
        f=ROOT/"runs/P2"/k/"receipt.json"
        r=inspect(k,s)
        if r is not None and f.exists():
            receipt=read_json(f)
            assert receipt["status"]=="PASS" and receipt["rows"]==r["rows"],k
            data.append(r)
            print("P3_VIEW_CONTRACT",k,r["rows"],len(r["partitions"]),r["view_identity_sha256"],flush=True)
    if len(data)==len(CONTRACTS):
        save_json(ROOT/"runs/P3/schema_units_keys/receipt.json",{"status":"PASS","views":len(data),
            "rows":sum(s["rows"] for s in data),"audit_scope":"Schema and partition row counts; writer verified uniqueness of scientific keys before publication.",
            "indexes":[s["view"]+"_schema.json" for s in data],"provenance":provenance([Path(__file__)])})
    else:
        print("P3_WAITING_FOR",[x for x in CONTRACTS if x not in {s["view"] for s in data}],flush=True)


if __name__=="__main__":
    main()
