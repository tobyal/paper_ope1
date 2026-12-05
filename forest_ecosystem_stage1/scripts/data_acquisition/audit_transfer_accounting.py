"""Measured HTTP data-body accounting with migrated-checkpoint deduplication.

This is a lower bound, not NIC traffic: failed requests, control messages,
unrecorded legacy downloads and protocol overhead cannot be reconstructed.
"""
import json,sqlite3,collections
import pandas as pd
from common import *
from forest_spatial_index import OUT

def run():
    db=sqlite3.connect(OUT/'quality_control/processing.sqlite');records={key:(ds,state,json.loads(p)) for key,ds,state,p in db.execute('SELECT id,dataset,state,provenance FROM jobs WHERE provenance IS NOT NULL')};events=[];seen=set()
    def original(key):
        visited=set()
        while key in records:
            if key in visited:raise ValueError('Migration provenance cycle')
            visited.add(key);p=records[key][2];migration=p.get('temporal_revision_migration') or p.get('resume_identity_migration')
            if not migration:return key
            key=migration['previous_processing_id']
        return key
    for key,(dataset,state,p) in records.items():
        root=original(key)
        if root in seen:continue
        seen.add(root);events.append(dict(category='successful_structured_source_reads',dataset=dataset,event_id=root,measured_payload_bytes=p.get('network_payload_bytes',0)))
    for path in (RAW/'representative_samples').rglob('*.verified.json'):
        proof=json.loads(path.read_text(encoding='utf-8'));events.append(dict(category='retained_representative_window_reads',dataset=proof['dataset'],event_id=proof.get('window_key',str(path)),measured_payload_bytes=proof.get('network_payload_bytes',0)))
    experiment_paths=[REPORT/'raw_vs_streaming_comparison.csv',*list((REPORT/'history').rglob('raw_vs_streaming_comparison.csv'))];hashes=set()
    for path in experiment_paths:
        sha=hash_file(path)
        if sha in hashes:continue
        hashes.add(sha)
        for row in pd.read_csv(path).to_dict('records'):
            if row['method']=='B':events.append(dict(category='raw_streaming_comparison_reads',dataset=row['dataset'],event_id=f'{sha}:{row["dataset"]}:{row["year"]}',measured_payload_bytes=row['network_payload_bytes']))
    for row in json.loads((REPORT/'modis_observation_doy_temporal_probe.json').read_text(encoding='utf-8')):
        events.append(dict(category='temporal_native_doy_probes',dataset='D3',event_id=row['region']+':'+row['item'],measured_payload_bytes=row['provenance']['network_payload_bytes']))
    headers=pd.read_csv(REPORT/'cog_block_header_measurements.csv')
    for row in headers.to_dict('records'):events.append(dict(category='compressed_block_metadata_only',dataset=row['dataset'],event_id=row['item']+':'+row['asset'],measured_payload_bytes=row['metadata_network_payload_bytes']))
    for path in (META/'paired_replay_transfers').glob('*.jsonl'):
        for row in map(json.loads,path.read_text(encoding='utf-8').splitlines()):events.append(dict(category='additional_native_pair_support_reads',dataset=row['dataset'],event_id=row['event_id'],measured_payload_bytes=row['network_payload_bytes']))
    frame=pd.DataFrame(events);assert not frame.duplicated(['category','event_id']).any();frame.to_csv(REPORT/'measured_transfer_events.csv',index=False)
    summary=frame.groupby(['category','dataset']).measured_payload_bytes.sum().reset_index();summary.to_csv(REPORT/'measured_transfer_summary.csv',index=False)
    total=int(frame.measured_payload_bytes.sum());save_json(REPORT/'measured_transfer_summary.json',dict(utc=now(),measured_payload_bytes=total,measured_payload_gib=total/1024**3,is_lower_bound=True,scope='recorded source-response bodies for structured processing, validation, representative windows, DOY probes and header planning; migrated records deduplicated',excluded=['failed or unrecorded responses','HTTP/TLS/proxy overhead','discovery/signing/auth/control calls','historical downloads','D5 bulk archive and static-tile downloads outside the streaming counter'],events=len(frame)))
    print(json.dumps(dict(measured_payload_bytes=total,measured_payload_gib=total/1024**3,events=len(frame))))

if __name__=='__main__':run()
