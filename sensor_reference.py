"""Commercial reference candidates and explicitly separate integration budgets.
NDAA labels report reviewed manufacturer claims, not procurement approval.
"""
from dataclasses import replace
from model import Scenario

DAY_BASELINE = Scenario(speed_mph=30,elapsed_s=600,altitude_ft=300,lighting='Day',
    visibility_m=10000,image_width=4096,hfov_deg=70,exposure_ms=2,
    thermal_image_width=1280,thermal_hfov_deg=32,thermal_exposure_ms=2,
    thermal_reference=False,thermal_contrast=.7,radar=False,map_sigma_m=.15,
    map_interval_s=1,range_sigma_m=.05,height_datum_sigma_m=.1,
    range_calibration_sigma_m=.03,camera_calibration_sigma_m=.05,
    attitude_sigma_deg=.05,timing_sigma_s=.005,map_latency_s=.1,
    motion_interval_s=.5,range_interval_s=.2,lidar_max_m=100,
    visual_velocity_sigma=.05,target_tolerance_m=1,vertical_tolerance_m=.5)
NIGHT_BASELINE = replace(DAY_BASELINE,lighting='Night unlit',thermal_reference=True,target_tolerance_m=1.5)

CATALOG = [
    dict(role='INS / IMU reference',make='VectorNav',model='VN-110E',
         performance='12 g; <1 W; <10 µg accel in-run bias; 0.6°/hr typical gyro bias; 0.05° RMS static / 1° RMS dynamic pitch-roll.',
         status='NDAA status not verified for this exact model',
         source='https://www.vectornav.com/products/detail/vn-110',
         limitation='Reference candidate only. Medium profile 18 µg / 1.5°/hr / 0.14°/√hr remains a generic budget; 0.05° residual in-flight projection error is not guaranteed by static accuracy.'),
    dict(role='Visible forward and downward references',make='Basler',model='a2A4096-30umBAS',
         performance='4096 × 3000; global shutter; 29.3 fps default; hardware trigger; <85 g without lens; ≈2.9 W.',
         status='NDAA status not verified for this exact model',
         source='https://docs.baslerweb.com/a2a4096-30umbas',
         limitation='Each installed viewpoint needs an actual camera. 70° lens, distortion calibration, exposure and velocity accuracy require integration testing.'),
    dict(role='Thermal reference',make='Teledyne FLIR',model='Boson SX8 801280A0032-6IXAAA',
         performance='1280 × 1024; 32° HFOV; 60 Hz; <2.25 W configuration dependent; 22.5 g without lens (CAD estimate); NETD ≤35/45 mK by grade with factory filters.',
         status='Manufacturer states NDAA compliant',
         source='https://oem.flir.com/products/boson-sx8/?model=801280A0032-6IXAAA&segment=oem&vertical=lwir',
         limitation='2 ms integration is an assumed operating point, not verified here. Contrast and thermal-to-map matching are system assumptions. Downward thermal view requires suitable mounting/additional hardware.'),
    dict(role='Downward range reference',make='LightWare',model='SF20/HA',
         performance='0.2–100 m on specified 70% albedo target; 7.5 g; ≈0.425 W typical; <1 cm at internal 20–30°C, <5 cm at 0–15/35–50°C, <10 cm at -20–0/50–60°C; 48–1250 readings/s.',
         status='Manufacturer states NDAA Section 848 compliant',
         source='https://lightwarelidar.com/wp-content/uploads/2025/12/SF20-HA-Product-Guide-rev-0.2.pdf',
         limitation='5 cm model sigma is an assumed budget, not a conversion of a vendor accuracy limit. At 300 ft, only ~8.6 m nominal range margin remains before tilt/reflectivity effects. Above 100 m the range source is rejected.'),
    dict(role='Barometer / temperature reference',make='Bosch Sensortec',model='BMP390',
         performance='2 × 2 mm package; typical relative pressure accuracy ±3 Pa (~0.25 m); absolute ±50 Pa; 3.2 µA at 1 Hz.',
         status='NDAA status not verified for this exact model',
         source='https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp390-ds002.pdf',
         limitation='Model uses generic 2 m barometer noise and 1.5 m floor, not the relative-pressure specification. Temperature is not an independent position fix and thermal bias drift is not explicitly simulated.'),
    dict(role='GNSS reference (when enabled)',make='u-blox',model='ZED-F9P series',
         performance='17 × 22 × 2.4 mm module; multiband RTK; published RTK 0.01 m + 1 ppm CEP.',
         status='NDAA status not verified for exact variant and carrier',
         source='https://content.u-blox.com/sites/default/files/ZED-F9P_ProductSummary_UBX-17005151.pdf',
         limitation='Disabled in day/night baselines. Model Available mode uses generic 1.5 m/axis noise and 0.8 m floor, not RTK. Antenna, corrections, variant and statistical convention matter.'),
    dict(role='Compute candidate (not simulated)',make='ModalAI',model='VOXL 2',
         performance='16 g board; published 0.1–7 W board range; VIO/SLAM interfaces and SDK.',
         status='Manufacturer states NDAA 2020 Section 848 compliant',
         source='https://docs.modalai.com/voxl2-feature-matrix/',
         limitation='No compute throughput, thermal, power or mass model. Does not guarantee this image-matching workload at 1 Hz.'),
    dict(role='Radar development reference (disabled by default)',make='Texas Instruments',model='IWR6843 family / TIDEP-01010',
         performance='Example configuration: 0.05 m/s Doppler resolution, 12.79 m range, 1.6 m/s native maximum velocity; configuration dependent.',
         status='NDAA status not verified for a complete radar assembly',
         source='https://www.ti.com/lit/ug/tiduei1c/tiduei1c.pdf',
         limitation='Not a qualified 0.01 m/s UAV ego-velocity sensor. Resolution ≠ accuracy. Radar toggle enables a generic assumed observation; no commercially qualified odometry module is assigned.'),
]

# Link every scenario field to either candidate hardware or a non-hardware budget.
LINKS = {}
def assign(fields, index, note):
    for field in fields.split(): LINKS[field]=(index,note)
assign('ins ins_profile accel_bias_ug gyro_bias_dph gyro_arw initial_tilt_deg',0,'Generic inertial model budget; not an exact VN-110E datasheet profile.')
assign('visible image_width hfov_deg exposure_ms',1,'Visible camera input; lens and acquisition operating point are integration assumptions.')
assign('thermal thermal_image_width thermal_hfov_deg thermal_exposure_ms thermal_contrast',2,'Thermal sensor reference; contrast is a model index, not NETD or detection probability.')
assign('lidar lidar_max_m range_sigma_m range_calibration_sigma_m range_interval_s',3,'Ranging budget/reference. Do not extrapolate accuracy or availability beyond qualified temperature, albedo and range.')
assign('barometer',4,'Generic barometer observations; temperature compensation is not explicitly modeled.')
assign('gps gps_outage_s gps_fault_m',5,'Generic GNSS availability/fault model. No RTK performance is assumed.')
assign('radar radar_velocity_sigma',7,'Generic radar odometry assumption; no verified commercial velocity-accuracy profile.')
BUDGET_NOTES = {
 'map_available':'Reference asset availability; no sensor make/model.',
 'map_sigma_m':'Assumed 0.15 m/axis absolute horizontal registration; requires surveyed checks. Pixel resolution is not registration accuracy.',
 'height_datum_sigma_m':'Assumed combined 0.10 m surface-elevation/datum sigma; requires current surface and vertical datum validation.',
 'map_interval_s':'Accepted image-map update interval; system/algorithm throughput, not camera frame rate.',
 'thermal_reference':'Compatible thermal reference or validated cross-modal matcher required at night; no supplied product guarantees it.',
 'reference_snow':'Reference-map appearance, not a sensor specification.',
 'fix_cutoff_s':'Injected map-update outage interval.',
 'visual_velocity_sigma':'Assumed metric visual velocity sigma at quality 1; thermal uses ×1.5. Requires measured VIO residuals.',
 'camera_calibration_sigma_m':'Residual camera/reference calibration budget; not sensor position accuracy.',
 'attitude_sigma_deg':'Residual attitude/boresight projection budget; static vendor attitude accuracy does not guarantee in-flight performance.',
 'timing_sigma_s':'Residual sensor synchronization budget after compensation; not a qualified hardware timestamp guarantee.',
 'map_latency_s':'Approximate compensated age budget; not a delayed-state estimator or measured processing latency.',
 'motion_interval_s':'Velocity observation cadence; system throughput, not IMU sample rate.',
 'initial_position_m':'Starting position sigma; requires initialization evidence.',
 'initial_velocity_mps':'Starting velocity sigma; requires initialization evidence.',
 'quality_threshold':'Heuristic acceptance threshold, not calibrated detection probability.',
 'map_fault_m':'Injected image-map residual for trust-gate testing.',
 'target_tolerance_m':'Horizontal acceptance requirement; does not change hardware accuracy.',
 'vertical_tolerance_m':'Vertical acceptance requirement; does not change hardware accuracy.',
 'seed':'Procedural image random seed; no sensor counterpart.',
}
def input_inventory(scenario):
    rows=[]
    for field,value in scenario.to_dict().items():
        if field in LINKS:
            index,note=LINKS[field]; c=CATALOG[index]
            rows.append({'Input':field,'Current value':str(value),'Make':c['make'],'Model / reference':c['model'],
                         'Published performance':c['performance'],'Assumption / attribute':note,'NDAA evidence':c['status'],'Source':c['source']})
        else:
            rows.append({'Input':field,'Current value':str(value),'Make':'Not applicable',
                         'Model / reference':'Mission / environment input' if field not in BUDGET_NOTES else 'System / reference-data budget',
                         'Published performance':'Not a sensor specification','Assumption / attribute':BUDGET_NOTES.get(field,'Mission or environmental setting; no sensor datasheet accuracy is implied.'),
                         'NDAA evidence':'Not a component claim','Source':''})
    return rows
