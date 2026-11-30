"""Illustrative sensor-envelope sensitivity, not sensor qualification.
Run from repository root: python research/check_sensor_envelopes.py
"""
from dataclasses import replace
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model import MODEL_VERSION, Scenario, simulate

study = json.loads((ROOT/'optimization_results.json').read_text())
base = Scenario(**next(d['settings'] for d in study['best'] if d['lighting']=='Day' and d['tier']=='Optimistic budget'))
cases = [
    ('Original optimistic daylight',base),
    ('100m range envelope at300ft',replace(base,lidar_max_m=100,range_sigma_m=.05,height_datum_sigma_m=.1,range_interval_s=.2,radar=False,attitude_sigma_deg=.05,map_sigma_m=.15)),
    ('100m range envelope at1000ft',replace(base,altitude_ft=1000,hfov_deg=50,lidar_max_m=100,radar=False)),
    ('GRF500 published range sigma at1000ft',replace(base,altitude_ft=1000,hfov_deg=50,lidar_max_m=500,range_sigma_m=.5,range_interval_s=.2,radar=False)),
    ('1deg projection error stress at300ft',replace(base,attitude_sigma_deg=1,radar=False)),
]
output=[]
for label,scenario in cases:
    r=simulate(scenario)
    row={'case':label,'horizontal_95_worst_after30_m':r['settled_horizontal_m'],
         'vertical_95_worst_after30_m':r['settled_vertical_m'],
         'lidar_quality':r['qualities']['LiDAR altimeter'],'settings':scenario.to_dict()}
    output.append(row)
    print(label,round(row['horizontal_95_worst_after30_m'],3),round(row['vertical_95_worst_after30_m'],3))
(ROOT/'research/sensor_envelope_sensitivity.json').write_text(json.dumps({
    'model_version':MODEL_VERSION,'warning':'Hypothetical envelope tests; not complete product profiles. Vendor accuracy statistics cannot generally be substituted for Gaussian sigma without qualification. Most optimistic assumptions remain unchanged.','cases':output},indent=2))
