from pathlib import Path
import copy,yaml
root=Path(__file__).resolve().parents[1]
base=yaml.safe_load((root/'configs/smoke.yaml').read_text())
real=copy.deepcopy(base)
real['run'].update(data_mode='real',device='auto',run_id='round1_real_pilot_seed42')
real['data'].pop('synthetic_grids',None)
real['data'].update(pilot_grids_min=100,pilot_grids_target=300,forest_map_policy='past_reference_year',target='EVI')
real['model'].update(train_stride_slots=4,max_train_windows=20000,max_val_windows=3000,max_test_windows=6000,bigru_max_epochs=30,early_stop_patience=5,xgb_trees=300,moirai_num_samples=100)
real['analysis']['bootstrap_replicates']=500
(root/'configs/real_pilot.yaml').write_text(yaml.safe_dump(real,sort_keys=False))
spatial=copy.deepcopy(real); spatial['split']['protocol']='spatial'; spatial['run']['run_id']='round1_real_spatial_seed42'
(root/'configs/real_spatial.yaml').write_text(yaml.safe_dump(spatial,sort_keys=False))
full=copy.deepcopy(real); full['run']['run_id']='round1_real_full_seed42'; full['data'].update(pilot_grids_target=1500)
(root/'configs/real_full.yaml').write_text(yaml.safe_dump(full,sort_keys=False))
