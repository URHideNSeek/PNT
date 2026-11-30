"""Streamlit entry point for the navigation trust simulator."""
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from model import INS_PROFILES, LEVELS, MODEL_VERSION, Scenario, compare, simulate
from sensor_reference import DAY_BASELINE, NIGHT_BASELINE, CATALOG, input_inventory
from scene import views

SCENE_VERSION = "0.3.0-commercial-camera-layers"

st.set_page_config(page_title="UR Navigation Lab", page_icon="◈", layout="wide")
st.markdown("""<style>
.stApp {background: #f4f7fb;}
h1,h2,h3 {color:#102c47;}
[data-testid="stMetric"] {background:white;border:1px solid #dce5ef;border-radius:12px;padding:16px;}
[data-testid="stSidebar"] {background:#e9eff6;}
.block-container {padding-top:4rem;}
[data-testid="stMetricLabel"] {white-space:normal;}
[data-testid="stMetricValue"] {font-size:1.7rem;}
</style>""", unsafe_allow_html=True)

st.title("Navigation trust lab")
st.caption("Version 0.3.0 · Navigation uncertainty simulator")
st.write("Explore how motion, altitude, light, and weather affect the observations supporting an aircraft's position estimate.")
st.warning("ASSUMPTION MODEL · Sensor quality, weather response, and position bounds are illustrative. Calibrate with measured sensor data before using the results for design acceptance.")

# Presets are applied before constructing widgets so every visible control reflects them.
PRESET_KEYS = {"speed_mph":"speed", "altitude_ft":"altitude", "distance_miles":"distance",
    "environment":"environment", "lighting":"lighting", "visibility_m":"visibility",
    "overcast":"overcast", "rain":"rain", "snow":"snow", "ground_snow":"ground_snow",
    "reference_snow":"reference_snow", "wet_window":"wet_window", "visible":"visible",
    "thermal":"thermal", "radar":"radar", "lidar":"lidar", "barometer":"barometer",
    "ins":"ins", "gps":"gps", "ins_profile":"profile", "map_available":"map_available",
    "thermal_reference":"thermal_reference", "map_sigma_m":"map_sigma", "map_interval_s":"map_interval",
    "fix_cutoff_s":"cutoff", "quality_threshold":"threshold", "image_width":"image_width",
    "hfov_deg":"fov", "exposure_ms":"exposure", "thermal_contrast":"thermal_contrast",
    "thermal_image_width":"thermal_image_width", "thermal_hfov_deg":"thermal_fov", "thermal_exposure_ms":"thermal_exposure",
    "lidar_max_m":"lidar_max", "visual_velocity_sigma":"visual_velocity", "radar_velocity_sigma":"radar_velocity",
    "initial_position_m":"position", "initial_velocity_mps":"velocity", "initial_tilt_deg":"tilt",
    "accel_bias_ug":"accel", "gyro_bias_dph":"gyro", "gyro_arw":"arw", "map_fault_m":"map_fault",
    "gps_fault_m":"gps_fault", "target_tolerance_m":"tolerance", "vertical_tolerance_m":"vertical_tolerance",
    "range_sigma_m":"range_sigma", "height_datum_sigma_m":"height_datum",
    "range_calibration_sigma_m":"range_calibration", "camera_calibration_sigma_m":"camera_calibration",
    "attitude_sigma_deg":"attitude_accuracy", "timing_sigma_s":"timing_accuracy", "map_latency_s":"map_latency",
    "motion_interval_s":"motion_interval", "range_interval_s":"range_interval"}
def apply_design(settings):
    for field, key in PRESET_KEYS.items():
        if field in settings:
            st.session_state[key] = settings[field]
    st.session_state["progress"] = 100

st.caption("Defaults: clear-weather daylight component-reference baseline; 1 m horizontal / ±0.5 m vertical targets. Sensor references and unverified integration assumptions are documented in the Sensors & input assumptions tab.")
day_button, night_button = st.columns(2)
day_button.button("Apply daylight baseline", on_click=apply_design, args=(DAY_BASELINE.to_dict(),))
night_button.button("Apply nighttime baseline", on_click=apply_design, args=(NIGHT_BASELINE.to_dict(),))
st.caption("Night baseline uses a 1.5 m horizontal / ±0.5 m vertical target and requires compatible thermal reference matching. Both baselines disable radar and assume a 100 m rangefinder.")
optimization_path = Path(__file__).with_name("optimization_results.json")
if optimization_path.exists():
    designs = json.loads(optimization_path.read_text())
    with st.expander("Earlier optimistic design study — not the defaults"):
        st.caption("Historical v0.2.0 study with optimistic, unvalidated budgets. These results are not a qualified commercial sensor configuration or the active baseline.")
        table = [{"Light": i["lighting"], "Budget": i["tier"], "Altitude (ft)": i["altitude_ft"],
                  "Horizontal 95% after 30 s (m)": round(i["worst_after_30s_horizontal_m"],3),
                  "Height 95% after 30 s (±m)": round(i["worst_after_30s_vertical_m"],3)} for i in designs["best"]]
        st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")
        st.download_button("Download earlier optimization study", json.dumps(designs,indent=2), "optimization_results.json", "application/json")

with st.sidebar:
    st.header("Scenario controls")
    with st.expander("Aircraft and mission", expanded=True):
        speed = st.slider("Groundspeed (mph)", 0, 80, 30, key="speed",
            help='Aircraft speed over the ground in miles per hour. At a fixed route distance, higher speed shortens flight time but increases image motion blur. Select zero to explore a timed hover.',
        )
        altitude = st.slider("Altitude AGL (ft)", 20, 1500, 300, step=10, key="altitude",
            help='Height above ground level in feet. Higher altitude enlarges the camera footprint and increases ground distance per pixel. LiDAR is excluded when this height exceeds its selected range. Altitude is constant during each run.',
        )
        distance = st.selectbox("Mission distance (statute miles)", [1.0, 5.0, 6.0, 10.0, 12.0], index=1, key="distance", disabled=speed == 0,
            help='Total route length in statute miles. Combined with groundspeed and mission progress, this sets elapsed flight time. Ten miles represents an outbound-and-return distance under constant conditions. Disabled during hover.',
        )
        if speed:
            duration = distance / speed * 3600
            st.caption(f"Constant-altitude leg duration · {duration / 60:.1f} min")
        else:
            duration = float(st.slider("Hover duration (s)", 15, 1800, 300, key="hover_duration",
                help='Total time spent hovering in seconds. Mission progress selects how much of this interval has elapsed. Hover keeps traveled distance at zero while navigation uncertainty can still grow.',
            ))
        progress = st.slider("Mission progress (%)", 1, 100, 100, key="progress",
            help='Point along the selected flight or hover interval, expressed as a percentage. This determines elapsed propagation time, distance traveled, and the scene sample shown.',
        )
        elapsed = max(.01, duration * progress / 100)
        environment = st.selectbox("Built environment", ["Suburban", "Urban", "Built rural", "Open field"], key="environment",
            help='Type of surroundings used to generate the scene and assign assumed landmark availability. Suburban, urban, built-rural, and open-field settings change structure density and source quality.',
        )
    with st.expander("Light and weather", expanded=True):
        lighting = st.selectbox("Illumination", ["Day", "Dusk", "Night lit", "Night unlit"], key="lighting",
            help='Available visible illumination. Darkness reduces visible-camera quality. Thermal sensing depends on thermal contrast and a compatible reference for absolute map fixes.',
        )
        overcast = st.checkbox("Overcast", key="overcast",
            help='Apply an assumed reduction in visible illumination and contrast. This represents cloud cover above the aircraft; reduced viewing distance is controlled separately by meteorological visibility.',
        )
        visibility = st.select_slider("Meteorological visibility (m)", [50,100,200,500,1000,2000,5000,10000], value=10000, key="visibility",
            help='Meteorological viewing distance in meters. Shorter visibility increases assumed atmospheric attenuation of visible, thermal, and LiDAR observations. The thermal response is illustrative and requires calibration.',
        )
        rain = st.selectbox("Rain", list(LEVELS), key="rain",
            help='Rain options use the following model values. Multipliers apply to source quality before other conditions (1.00 = no rain penalty).\n\nNone: intensity 0.00; visible 1.00, thermal 1.00, radar 1.00, LiDAR 1.00.\n\nLow: intensity 0.25; visible 0.8625, thermal 0.90, radar 0.9375, LiDAR 0.8375.\n\nMedium: intensity 0.60; visible 0.67, thermal 0.76, radar 0.85, LiDAR 0.61.\n\nHigh: intensity 1.00; visible 0.45, thermal 0.60, radar 0.75, LiDAR 0.35.\n\nThese are illustrative coefficients, not measured detection probabilities. Rainfall rates in mm/hr are not calibrated; visibility is set separately.',
        )
        snow = st.selectbox("Falling snow", list(LEVELS), key="snow",
            help='Falling-snow options use the following model values. Multipliers apply to source quality before other conditions (1.00 = no falling-snow penalty).\n\nNone: intensity 0.00; visible 1.00, thermal 1.00, radar 1.00, LiDAR 1.00.\n\nLow: intensity 0.25; visible 0.825, thermal 0.8625, radar 0.955, LiDAR 0.8125.\n\nMedium: intensity 0.60; visible 0.58, thermal 0.67, radar 0.892, LiDAR 0.55.\n\nHigh: intensity 1.00; visible 0.30, thermal 0.45, radar 0.82, LiDAR 0.25.\n\nThese are illustrative coefficients, not measured detection probabilities. Snowfall rates in cm/hr or liquid-equivalent mm/hr are not calibrated. Ground snow cover and visibility are separate controls. Rain and snow multipliers multiply when both are selected.',
        )
        ground_snow = st.checkbox("Snow-covered ground", key="ground_snow",
            help='Cover the generated ground with snow. This changes appearance and assumed texture or thermal contrast. A mismatch with the reference imagery further reduces map-match quality.',
        )
        wet_window = st.checkbox("Wet / obscured sensor window", key="wet_window",
            help='Simulate droplets or contamination on the sensor window. This blurs the images and reduces visible, thermal, and LiDAR quality. It does not model water penetration or hardware damage.',
        )
    with st.expander("Sensors and GPS", expanded=True):
        gps = st.selectbox("GNSS mode", ["Unavailable", "Available", "Outage after launch", "Misleading position"], key="gps",
            help='Unavailable: 0 GNSS updates throughout the run.\n\nAvailable: candidate position observations every 2 s (0.5 Hz), with 1.5 m measurement noise (1σ per axis) and a 0.8 m systematic uncertainty floor per axis.\n\nOutage after launch: same 2 s cadence and noise before the selected loss time (default 60 s); 0 GNSS observations at or after that time.\n\nMisleading position: same cadence and nominal noise, plus the injected residual (default 100 m, adjustable 0–1,000 m under Initialization and fault injection).\n\nEvery candidate passes a scalar 3σ residual gate: limit = 3 × sqrt(predicted position variance + 2.25 m²). Eligible GNSS may remain unselected when an eligible map fix has lower variance. The 0.8 m floor is not a guaranteed accuracy or a 95% radius. A selected misleading fix invalidates modeled position assurance.',
        )
        outage = st.number_input("GNSS loss after (s)", 0., 20000., 60., step=10., key="outage",
            help='Seconds after launch when GNSS becomes unavailable. GNSS observations at or after this time are withheld. An outage later than the current mission progress has not yet occurred.',
        ) if gps == "Outage after launch" else 0.
        ins = st.checkbox("INS / IMU available", True, key="ins",
            help='Enable inertial propagation using the selected accuracy assumptions. With INS disabled, the diagnostic model assumes external metric velocity observations and separate aircraft stabilization.',
        )
        profile = st.selectbox("INS accuracy assumption", list(INS_PROFILES), index=1, key="profile", disabled=not ins,
            help='Values are listed as accelerometer bias (µg), gyro bias (deg/hr), and gyro angle random walk (deg/√hr).\n\nLower drift assumption: 10 µg; 0.6 deg/hr; 0.12 deg/√hr.\n\nMedium drift assumption: 18 µg; 1.5 deg/hr; 0.14 deg/√hr.\n\nHigher drift assumption: 100 µg; 8 deg/hr; 0.30 deg/√hr.\n\nCustom: uses the three custom fields under Initialization and fault injection. Initial defaults are 18 µg, 1.5 deg/hr, and 0.14 deg/√hr; ranges are 1–1,000 µg, 0.01–100 deg/hr, and 0.01–5 deg/√hr. Previously entered custom values are retained.\n\nOne µg = 0.00000980665 m/s². Higher errors increase uncertainty when aiding cannot constrain it. These are generic model assumptions, not vendor specifications or fixed position-error guarantees. Actual modeled position tolerance also depends on time, initialization, and accepted aiding observations.',
        )
        visible = st.checkbox("Visible forward + downward cameras", True, key="visible",
            help='Enable the forward and downward visible cameras for motion aiding and image-map matches. Disabling them removes their observations and replaces their views with a disabled-camera placeholder.',
        )
        thermal = st.checkbox("Thermal / LWIR camera", True, key="thermal",
            help='Enable the thermal/LWIR camera for relative-motion aiding. Absolute thermal map updates also require a compatible reference or validated cross-modal matcher. Disabling thermal removes its observations.',
        )
        radar = st.checkbox("Active radar · transmission enabled", False, key="radar",
            help='Enable transmitting radar and its assumed velocity observations. It may improve relative motion when camera aiding is weak. This version does not provide absolute radar map fixes.',
        )
        lidar = st.checkbox("Downward LiDAR altimeter", True, key="lidar",
            help='Enable downward ranging within the selected maximum range and quality limits. It constrains vertical position under an assumed known-surface datum. A single range return does not locate the aircraft horizontally.',
        )
        barometer = st.checkbox("Barometer", True, key="barometer",
            help='Enable pressure-height observations. They constrain vertical uncertainty using assumed observation noise and a datum floor. They do not directly provide horizontal position.',
        )
    with st.expander("Reference map and trust"):
        map_available = st.checkbox("Georeferenced map available", True, key="map_available",
            help='Allow accepted georeferenced image matches to constrain horizontal position. Without the map, cameras can still provide relative motion, but absolute drift corrections require another source such as GNSS.',
        )
        thermal_reference = st.checkbox("Compatible thermal reference / validated cross-modal matcher", False, key="thermal_reference", disabled=not map_available or not thermal,
            help='Assume a suitable thermal reference or validated matcher between thermal and reference imagery is available. This allows eligible thermal observations to provide absolute map updates. Requires thermal sensing and an available map.',
        )
        reference_snow = st.checkbox("Reference imagery also shows snow", False, key="reference_snow", disabled=not map_available,
            help='Indicate whether the reference imagery shows snow-covered ground. Matching reference and current cover avoids the additional snow-mismatch penalty. This setting applies only to map matching.',
        )
        map_sigma = st.number_input("Map registration uncertainty, 1σ per axis (m)", .01, 100., 0.15, step=.01, key="map_sigma", disabled=not map_available,
            help='One-standard-deviation uncertainty in map georegistration, per horizontal axis, in meters. Larger values limit the accuracy of absolute image fixes even when the visual match looks strong.',
        )
        map_interval = st.slider("Nominal map-fix interval (s)", .2, 120., 1.0, step=.2, key="map_interval", disabled=not map_available,
            help='Nominal seconds between attempted absolute image-map fixes. Updates occur at the exact selected interval when image quality is sufficient and fixes have not been withheld.',
        )
        cutoff_max = min(600, max(1, int(elapsed)))
        if st.session_state.get("cutoff", 0) > cutoff_max:
            st.session_state["cutoff"] = cutoff_max
        cutoff = st.slider("Withhold map fixes for final (s)", 0, cutoff_max, 0, key="cutoff", disabled=not map_available,
            help='Withhold map fixes during this final number of seconds before the selected mission-progress point. Use it to explore missed landmarks near handoff. GNSS and relative-motion observations remain governed by their own settings.',
        )
        threshold = st.slider("Minimum assumed quality index", .05, .8, 0.2, .05, key="threshold",
            help='Minimum assumed source quality on a zero-to-one scale for eligibility. Raising it rejects more low-quality observations. The quality score is a heuristic, not a calibrated probability of detection.',
        )
    with st.expander("Camera and ranging assumptions"):
        image_width = st.selectbox("Visible camera width (pixels)", [640,1280,1920,3840,4096], index=4, key="image_width", disabled=not visible,
            help='Horizontal camera sampling in pixels. More pixels reduce ground distance per pixel for a fixed altitude and field of view. The selected sampling also affects the displayed image detail.',
        )
        fov = st.slider("Visible horizontal field of view (degrees)", 30, 110, 70, key="fov", disabled=not visible,
            help='Horizontal camera field of view in degrees. A wider angle shows more ground but spreads the same pixels across a larger footprint, affecting sampling and motion blur.',
        )
        exposure = st.slider("Visible exposure time (ms)", .1, 40., 2.0, .1, key="exposure", disabled=not visible,
            help='Camera exposure or integration interval in milliseconds. Longer exposure changes visible brightness and increases motion smear when the aircraft moves. Thermal integration is controlled separately.',
        )
        thermal_image_width = st.selectbox("Thermal camera width (pixels)", [320,640,1280,1920,3840], index=2, key="thermal_image_width", disabled=not thermal,
            help="Separate thermal sampling. Reference Boson SX8 is 1280 pixels wide. Larger settings are custom hypothetical capabilities, not verified for this camera.")
        thermal_fov = st.slider("Thermal horizontal field of view (degrees)", 10, 110, 32, key="thermal_fov", disabled=not thermal,
            help="Thermal lens field of view. The referenced Boson SX8 SKU has 32° HFOV. Other values require a different verified lens or camera.")
        thermal_exposure = st.slider("Thermal integration assumption (ms)", .1, 40., 2.0, .1, key="thermal_exposure", disabled=not thermal,
            help="Thermal integration interval for the illustrative blur model. 2 ms is an assumed operating point; detector noise versus integration time is not modeled and this is not a verified vendor integration setting.")
        thermal_contrast = st.slider("Thermal contrast assumption", .05, 1., 0.7, .05, key="thermal_contrast", disabled=not thermal,
            help='Assumed distinguishability of thermal features on a zero-to-one scale. Lower contrast reduces thermal image detail and observation quality. This is an illustrative parameter rather than a measured temperature difference.',
        )
        lidar_max = st.number_input("Selected LiDAR maximum range (m)", 5., 1000., 100.0, step=10., key="lidar_max", disabled=not lidar,
            help='Maximum usable range of the selected downward LiDAR in meters. The range source is rejected above this height; weather and window quality can also make it unusable below the limit.',
        )
        visual_velocity = st.number_input("Visual velocity noise at quality 1, 1σ (m/s)", .01, 5., 0.05, step=.01, key="visual_velocity", disabled=not visible and not thermal,
            help='One-standard-deviation velocity noise in meters per second at source quality one. Actual modeled noise increases as image quality falls. Thermal uses an additional factor of 1.5. It affects position only when camera motion aiding is selected.',
        )
        radar_velocity = st.number_input("Radar velocity noise at quality 1, 1σ (m/s)", .01, 5., 0.15, step=.01, key="radar_velocity", disabled=not radar,
            help='One-standard-deviation radar velocity noise in meters per second at quality one. Actual modeled noise increases as radar quality falls. Applies when radar is enabled and its velocity observation is selected.',
        )
    with st.expander("Accuracy budgets and update rates"):
        range_sigma = st.number_input('Range noise at quality 1, 1σ (m)', 0.01, 2.0, 0.05, step=0.01, format="%.3f", key='range_sigma', disabled=not lidar, help='Random range uncertainty before weather-quality scaling. Sensor accuracy must be measured at the actual range and target reflectivity.')
        height_datum = st.number_input('Surface elevation / datum uncertainty, 1σ (m)', 0.01, 5.0, 0.1, step=0.01, format="%.3f", key='height_datum', disabled=not lidar, help='Combined uncertainty of mapped surface elevation and vertical datum alignment. A range return alone cannot determine absolute altitude.')
        range_calibration = st.number_input('Range calibration uncertainty, 1σ (m)', 0.0, 1.0, 0.03, step=0.01, format="%.3f", key='range_calibration', disabled=not lidar, help='Residual systematic ranging and mounting calibration error. Retained in the vertical observation floor.')
        camera_calibration = st.number_input('Camera/map calibration uncertainty, 1σ (m)', 0.0, 1.0, 0.05, step=0.01, format="%.3f", key='camera_calibration', disabled=not map_available, help='Horizontal residual calibration error beyond map registration and image sampling. Retained per axis.')
        attitude_accuracy = st.number_input('Attitude/boresight uncertainty, 1σ (deg)', 0.0, 1.0, 0.05, step=0.001, format="%.3f", key='attitude_accuracy', disabled=not map_available, help='Residual angular projection error, converted to horizontal uncertainty using altitude × angle in radians. Separate from initial INS tilt.')
        timing_accuracy = st.number_input('Residual timestamp uncertainty, 1σ (s)', 0.0, 1.0, 0.005, step=0.001, format="%.3f", key='timing_accuracy', disabled=not map_available, help='Residual synchronization uncertainty after compensation. Horizontal uncertainty contribution is groundspeed × timestamp uncertainty.')
        map_latency = st.number_input('Compensated map-processing age (s)', 0.0, 5.0, 0.1, step=0.05, format="%.3f", key='map_latency', disabled=not map_available, help='Approximate compensated fix-age uncertainty uses velocity noise × age. This is not a delayed-state estimator. Without velocity aiding the model uses speed × age.')
        motion_interval = st.number_input('Motion observation interval (s)', 0.1, 10.0, 0.5, step=0.1, format="%.3f", key='motion_interval', disabled=not visible and not thermal and not radar, help='Interval for accepted camera/radar velocity candidates. GNSS and barometer keep a separate 2 s cadence.')
        range_interval = st.number_input('Range observation interval (s)', 0.1, 10.0, 0.2, step=0.1, format="%.3f", key='range_interval', disabled=not lidar, help='Interval between candidate downward-range observations. Shorter intervals reduce vertical growth between observations.')
    with st.expander("Initialization and fault injection"):
        position = st.number_input("Initial position uncertainty, 1σ (m)", .01, 100., 1.0, step=.1, key="position",
            help='One-standard-deviation starting position uncertainty in meters. It initializes horizontal and vertical uncertainty before observations are processed. Later aiding may reduce its effect.',
        )
        velocity = st.number_input("Initial velocity uncertainty, 1σ (m/s)", .01, 5., 0.1, step=.01, key="velocity",
            help='One-standard-deviation starting velocity uncertainty in meters per second. It initializes both horizontal and vertical motion uncertainty. Better observations can constrain this error over time.',
        )
        tilt = st.number_input("Initial tilt uncertainty, 1σ (deg)", .001, 5., 0.05, step=.01, format="%.3f", key="tilt", disabled=not ins,
            help='One-standard-deviation initial attitude tilt uncertainty in degrees. Tilt projects gravity into the horizontal acceleration estimate, increasing position uncertainty when aiding is insufficient. Applies when INS is enabled.',
        )
        accel = st.number_input("Custom accel bias assumption (µg)", 1., 1000., 18.0, step=1., key="accel", disabled=not ins or profile != "Custom",
            help='Custom accelerometer bias uncertainty in micro-g, where one micro-g is one millionth of standard gravity. Larger bias drives greater inertial drift. Active only with INS enabled and the Custom profile selected.',
        )
        gyro = st.number_input("Custom gyro bias assumption (deg/hr)", .01, 100., 1.5, step=.1, key="gyro", disabled=not ins or profile != "Custom",
            help='Custom gyro bias uncertainty in degrees per hour. It drives increasing tilt uncertainty and associated horizontal drift. Active only with INS enabled and the Custom profile selected.',
        )
        arw = st.number_input("Custom gyro ARW (deg/√hr)", .01, 5., 0.14, step=.01, key="arw", disabled=not ins or profile != "Custom",
            help='Custom gyro angle random walk in degrees per square-root hour. It represents angular noise that accumulates in inertial propagation. Active only with INS enabled and the Custom profile selected.',
        )
        map_fault = st.number_input("Injected map residual (m)", 0., 1000., 0.0, step=5., key="map_fault", disabled=not map_available,
            help='Injected instantaneous map-position residual in meters. The trust gate compares it with predicted and observation uncertainty. A selected nonzero injected residual invalidates the displayed position-assurance claim.',
        )
        gps_fault = st.number_input("Injected misleading GNSS residual (m)", 0., 1000., 100.0, step=5., key="gps_fault", disabled=gps != "Misleading position",
            help='Injected GNSS-position residual in meters for Misleading position mode. Large offsets may be rejected; small offsets or large predicted uncertainty may allow acceptance. Acceptance invalidates the modeled assurance claim.',
        )

st.subheader("Your navigation tolerances")
horizontal_control, vertical_control = st.columns(2)
tolerance = horizontal_control.slider("Horizontal tolerance · radius (m)", 0.10, 10.0, 1.0, step=0.10, format="%.2f", key="tolerance",
    help="Choose a horizontal radius from 10 cm to 10 m. The model calculates the probability of horizontal error being inside this circle and checks whether it is at least 95%. Changing the requirement does not improve sensor accuracy.")
vertical_tolerance = vertical_control.slider("Vertical tolerance · ± height (m)", 0.10, 10.0, 0.5, step=0.10, format="%.2f", key="vertical_tolerance",
    help="Choose a vertical error allowance from ±10 cm to ±10 m. The model calculates the probability of height error being within this allowance and checks whether it is at least 95%. This is separate from horizontal confidence.")

scenario = Scenario(speed_mph=speed, altitude_ft=altitude, distance_miles=distance, elapsed_s=elapsed,
    environment=environment, lighting=lighting, visibility_m=visibility, overcast=overcast,
    rain=rain, snow=snow, ground_snow=ground_snow, reference_snow=reference_snow, wet_window=wet_window,
    visible=visible, thermal=thermal, radar=radar, lidar=lidar, barometer=barometer, ins=ins,
    gps=gps, gps_outage_s=outage, ins_profile=profile, accel_bias_ug=accel, gyro_bias_dph=gyro, gyro_arw=arw,
    initial_position_m=position, initial_velocity_mps=velocity, initial_tilt_deg=tilt,
    map_available=map_available, thermal_reference=thermal_reference, map_sigma_m=map_sigma,
    map_interval_s=map_interval, fix_cutoff_s=cutoff, quality_threshold=threshold,
    target_tolerance_m=tolerance, vertical_tolerance_m=vertical_tolerance, hfov_deg=fov, image_width=image_width, exposure_ms=exposure,
    thermal_image_width=thermal_image_width, thermal_hfov_deg=thermal_fov, thermal_exposure_ms=thermal_exposure,
    thermal_contrast=thermal_contrast, lidar_max_m=lidar_max, visual_velocity_sigma=visual_velocity,
    radar_velocity_sigma=radar_velocity, range_sigma_m=range_sigma, height_datum_sigma_m=height_datum,
    range_calibration_sigma_m=range_calibration, camera_calibration_sigma_m=camera_calibration,
    attitude_sigma_deg=attitude_accuracy, timing_sigma_s=timing_accuracy, map_latency_s=map_latency,
    motion_interval_s=motion_interval, range_interval_s=range_interval, map_fault_m=map_fault, gps_fault_m=gps_fault)

@st.cache_data(show_spinner=False, max_entries=32)
def calculate(s, model_version):
    return simulate(s)

@st.cache_data(show_spinner=False, max_entries=16)
def render(s, qualities, smear, model_version, scene_version):
    return views(s, {"qualities": qualities, "smear_px": smear})

if not ins:
    st.info("INS disabled · diagnostic case assumes independently supplied metric visual/radar velocity and separate aircraft stabilization. A monocular camera requires a source of metric scale.")
result = calculate(scenario, MODEL_VERSION)
images = render(scenario, result["qualities"], result["smear_px"], MODEL_VERSION, SCENE_VERSION)
# Retain the exact normal-entry result for UI regression tests and reproducibility.
st.session_state["current_scenario"] = scenario.to_dict()
st.session_state["current_result"] = result

def distance_label(meters):
    return f"{meters * 100:.2f} cm" if meters < 1 else f"{meters:,.3f} m"

st.subheader("Do I have enough data to meet my tolerance?")
if not result["credible"]:
    st.error("UNKNOWN · A misleading position update was accepted. The model cannot support a reliable horizontal tolerance or confidence claim.")
elif result["radius_m"] <= tolerance and result["vertical_m"] <= vertical_tolerance:
    st.success(f"YES, IN THIS MODEL · The available data supports your {distance_label(tolerance)} horizontal tolerance and ±{distance_label(vertical_tolerance)} vertical tolerance, each at 95% modeled confidence.")
else:
    st.warning(f"NO, IN THIS MODEL · At least one tolerance is not met at 95% modeled confidence. Horizontal: {'PASS' if result['radius_m'] <= tolerance else 'FAIL'} (required {distance_label(tolerance)}). Vertical: {'PASS' if result['vertical_m'] <= vertical_tolerance else 'FAIL'} (required ±{distance_label(vertical_tolerance)}).")
if result["credible"]:
    st.write(f"**Where could I be?** Within **{distance_label(result['radius_m'])} horizontally** of the estimated position at **95% modeled confidence**. Height error is separately **±{distance_label(result['vertical_m'])} at 95%**.")
    st.write(f"**Confidence within your selected {distance_label(tolerance)} radius:** **{100 * result['within_tolerance']:.1f}%** under the model assumptions.")
st.write(f"**Confidence within ±{distance_label(vertical_tolerance)} height:** **{100 * result['within_vertical_tolerance']:.1f}%** under the model assumptions.")
st.caption("This simulator estimates uncertainty, not live coordinates. Confidence is calculated from assumed error statistics; it is not a measured mission-success probability. Horizontal and vertical 95% bounds are separate, not a joint 3D guarantee.")
metrics = st.columns(2)
metrics[0].metric("Horizontal radius · 95%", distance_label(result["radius_m"]) if result["credible"] else "Unknown",
    help="A circle around the estimated horizontal position containing 95% of positions under the isotropic Gaussian model. This is a radius, not a diameter or ± error on each axis. An accepted injected fault invalidates it.")
metrics[1].metric("Height error · 95%", "±" + distance_label(result["vertical_m"]),
    help="Separate vertical 95% interval around estimated height. It depends on inertial propagation, range and barometer assumptions. It is not terrain clearance or a joint 3D bound.")
metrics_more = st.columns(2)
metrics_more[0].metric("Last absolute fix", f"{result['last_fix_age_s']:.0f} s ago",
    help="Time since the last selected GNSS or georeferenced image update. If none was selected, this is time since initialization. A recent fix is not by itself proof of correct location.")
metrics_more[1].metric("Confidence within tolerance", f"{100 * result['within_tolerance']:.1f}%" if result["within_tolerance"] is not None else "Unknown",
    help="Modeled probability that horizontal error is inside your Required horizontal radius. This differs from the 95% radius: the radius fixes confidence at 95%, while this metric fixes your chosen radius and calculates confidence. Invalidated when an injected misleading fix is selected.")
st.write(f"**Position evidence:** latest absolute reference **{result['last_fix']}** · relative-motion source **{result['velocity_source']}**.")
if result["last_fix"] == "Initial alignment":
    st.info("No absolute position correction has been selected. The estimate relies on the starting position and motion propagation.")
if profile != "Custom" and ins:
    a_bias, g_bias, random_walk = INS_PROFILES[profile]
    st.caption(f"Effective INS inputs · {a_bias:g} µg accel bias · {g_bias:g} deg/hr gyro bias · {random_walk:g} deg/√hr ARW. Custom fields activate when Custom is selected.")
st.caption(f"{elapsed/60:.1f} min elapsed · {speed * elapsed/3600:.2f} mi traveled · constant {altitude} ft AGL · relative aiding: {result['velocity_source']}")

st.write(f"**Worst bounds after the first 30 s (including just before updates):** horizontal **{distance_label(result['settled_horizontal_m'])}** · height **±{distance_label(result['settled_vertical_m'])}**.")
st.caption(f"Full-run maxima including initialization: horizontal {distance_label(result['worst_horizontal_m'])}; height ±{distance_label(result['worst_vertical_m'])}. Endpoint pass/fail above does not guarantee the tolerance was met throughout the run.")

scene_tab, layers_tab, uncertainty_tab, assumptions_tab, sensors_tab = st.tabs(["Scene & sensor views", "Image processing layers", "Position & trust", "Assumptions & exports", "Sensors & input assumptions"])
with scene_tab:
    st.subheader("Ahead of the aircraft")
    st.caption("Procedural scene sampled at the selected altitude. Weather and speed effects are illustrative; the renderer does not calculate sensor detection or drive a computer-vision algorithm.")
    st.image(images["Reference scene"], caption="Reference geometry · clear daylight", width="stretch")
    left, right = st.columns(2)
    left.image(images["Visible forward"], caption="Visible forward · scene appearance" + (" · SENSOR DISABLED" if not visible else ""), width="stretch")
    right.image(images["Thermal forward"], caption="Synthetic thermal contrast · grayscale" + (" · SENSOR DISABLED" if not thermal else ""), width="stretch")
    left, right = st.columns(2)
    left.image(images["Visible downward"], caption="Visible downward · navigation footprint", width="stretch")
    right.image(images["Radar returns"], caption="Radar · schematic returns and clutter", width="stretch")
    st.dataframe(result["sensors"], hide_index=True, width="stretch")
    st.caption("Quality index 0–100 is an assumed observability score. It is separate from a calibrated detection probability or navigation confidence.")
    st.write(f"Ground sampling at nadir · **{scenario.ground_sample_m * 100:.1f} cm/pixel**. Exposure motion smear at nadir · **{result['smear_px']:.2f} pixels**.")
    st.write(f"LiDAR · **{'usable range assumption' if result['qualities']['LiDAR altimeter'] >= threshold else 'unavailable or rejected'}** at {scenario.altitude_m:.1f} m AGL; selected maximum {lidar_max:.0f} m. Barometer · **{'enabled' if barometer else 'disabled'}**.")
with layers_tab:
    st.subheader("Camera image and processing layers")
    camera = st.selectbox("Camera view", list(images["Camera layers"]), key="processing_camera",
        help="Select the camera viewpoint and modality. All four panels use that source and its geometry. A disabled source shows placeholders. The downward thermal option is a simulated viewpoint, not an additional declared onboard camera.")
    is_thermal = "thermal" in camera
    enabled = thermal if is_thermal else visible
    if not enabled:
        st.info("Selected camera is disabled. Enable its sensor in the sidebar or select another camera.")
    if camera == "Downward thermal (simulated viewpoint)":
        st.caption("Simulated downward thermal viewpoint; availability on an aircraft requires suitable camera mounting or another thermal camera.")
    st.caption(f"Selected source: {camera}. Edges use this rendered image; scene labels and candidate tracks use the matching synthetic geometry. Labels are ground truth, not visibility-filtered semantic detections; tracks are candidate markers, not measured optical flow.")
    selected_layers = images["Camera layers"][camera]
    for names in [("Source image", "Edge features"), ("Scene labels", "Candidate tracks")]:
        columns = st.columns(2)
        for column, name in zip(columns, names):
            column.image(selected_layers[name], caption=f"{camera} · {name}", width="stretch")
    st.write("Scene colors · ground green · roads gray · buildings tan · trees dark green · sky blue.")
    st.dataframe(pd.DataFrame([
        ["Image validity", "Timestamps, exposure, blur, window state", "Quality mask / reject"],
        ["Features", "Corners, edges, scales", "Odometry candidates"],
        ["Scene interpretation", "Buildings, roads, trees, sky, unknown", "Landmark suitability"],
        ["Motion consistency", "Multiple frames + IMU", "Static / dynamic / unknown"],
        ["Geometry", "Multiple views + valid range", "Shape and geometric residuals"],
        ["Reference matching", "Observation + compatible reference", "Candidate absolute correction"],
        ["Trust evidence", "Age, covariance, residuals, dependencies", "Accept / degrade / reject"],
    ], columns=["Layer", "Inputs", "Output"]), hide_index=True, width="stretch")
    st.caption("Thermal and visible products share scene geometry but retain separate preprocessing and reference compatibility. Outputs derived from one image or IMU remain correlated.")
with uncertainty_tab:
    st.subheader("Position uncertainty through the leg")
    figure = go.Figure()
    for column, color in [("Horizontal 95% radius (m)", "#147d92"), ("Vertical 95% half-width (m)", "#9b62c5")]:
        figure.add_trace(go.Scatter(x=result["peak_history"]["Time (s)"]/60, y=result["peak_history"][column], name=column, line={"color":color,"width":3}))
    figure.add_hline(y=tolerance, line_dash="dot", line_color="#d38832", annotation_text="Horizontal tolerance")
    figure.add_hline(y=vertical_tolerance, line_dash="dash", line_color="#9b62c5", annotation_text="Vertical tolerance")
    figure.update_layout(xaxis_title="Elapsed time (min)", yaxis_title="Meters", height=390, margin={"l":20,"r":20,"t":30,"b":20}, legend={"orientation":"h","y":1.17})
    st.plotly_chart(figure, width="stretch")
    st.caption("Horizontal radius assumes isotropic Gaussian errors. Vertical is a separate 95% interval, not a joint 3D 95% bound. Curves are nominal if a fault was accepted.")
    st.subheader("Same conditions, different navigation availability")
    st.dataframe(compare(scenario).round(3), hide_index=True, width="stretch")
    st.subheader("Trust decisions")
    st.write(f"Best relative-motion observation in this model · **{result['velocity_source']}**. Latest selected absolute source · **{result['last_fix']}**.")
    st.caption("Only selected updates affect covariance. Eligible alternatives remain visible. A 3σ scalar residual gate checks injected offsets. Large propagated uncertainty can allow a misleading fix through; the app then suppresses its assurance claim. This gate alone does not establish spoofing detection.")
    if not result["events"].empty:
        st.dataframe(result["events"], hide_index=True, width="stretch", height=240)
    else:
        st.info("No absolute position observations were available in this scenario.")
with assumptions_tab:
    st.subheader("What the model computes")
    st.markdown("""
- Each horizontal axis propagates position, velocity, accelerometer bias, tilt, and gyro bias covariance in SI units. INS profiles are generic sensitivity assumptions.
- Camera/radar velocity aiding uses the best eligible observation in the family. Absolute aiding selects the lowest-variance eligible GNSS or map observation at each step. Other observations remain visible for diagnostics.
- Map registration and height datum floors prevent repeated observations from averaging systematic errors toward zero. A 0.5% distance-dependent odometry reserve, divided by quality, grows between absolute fixes.
- GNSS is modeled at 1.5 m per-axis measurement noise with a 0.8 m systematic floor. A map fix includes the selected map registration uncertainty plus image sampling and quality.
- LiDAR constrains vertical position only under the assumed known-surface datum, with configurable range noise, surface/datum uncertainty, and calibration floors. Barometer uses 2 m observation noise and a 1.5 m floor. Disabling both lets vertical uncertainty grow.
- Without INS, a constant-velocity model assumes 1.5 m/s²/√Hz unmeasured-acceleration noise density. It is a diagnostic comparison; flight control availability is outside this simulator.
- Weather response, scene texture, snow mismatch, thermal contrast, quality threshold, and odometry reserve are unvalidated model coefficients. Night vision and thermal availability are conditional. Rain/snow levels are qualitative, without calibrated mm/hr equivalents.
- Image-map uncertainty also includes residual calibration, altitude-projected boresight error, timestamp uncertainty and approximate compensated processing age. These are independent Gaussian budget assumptions, not validated integrity bounds.
- Conditions and altitude remain constant over each run. The mission-progress selector changes elapsed propagation and the sampled scene. Climb dynamics, terrain clearance, energy, controller response, and moving-obstacle avoidance are outside this version.
""")
    st.subheader("Sources supporting the architecture")
    st.markdown("""
[VINS-Mono](https://arxiv.org/abs/1708.03852) supports camera–IMU state estimation. [VPAIR](https://arxiv.org/abs/2205.11567) provides an aerial reference-matching benchmark. [Thermal gain calibration](https://ntrs.nasa.gov/citations/20220001567) describes photometric issues relevant to thermal tracking. These sources motivate the structure; the app's weather coefficients are engineering assumptions.
""")
    scenario_json = json.dumps({"model_version": MODEL_VERSION, "scenario": scenario.to_dict()}, indent=2)
    st.download_button("Download scenario JSON", scenario_json, "pnt_scenario.json", "application/json")
    st.download_button("Download between-update bounds CSV", result["peak_history"].to_csv(index=False), "pnt_between_updates.csv", "text/csv")
    st.download_button("Download uncertainty CSV", result["history"].to_csv(index=False), "pnt_uncertainty.csv", "text/csv")
    st.download_button("Download source quality CSV", result["sensors"].to_csv(index=False), "pnt_source_quality.csv", "text/csv")
    st.download_button("Download trust events CSV", result["events"].to_csv(index=False), "pnt_trust_events.csv", "text/csv")
    st.code(scenario_json, language="json")

with sensors_tab:
    st.subheader("Sensor references and input assumptions")
    st.write("The commercial search was a candidate screen, not an NDAA-only shortlist or an exhaustive best-on-market ranking. Manufacturer compliance claims are identified below; unverified does not mean noncompliant. No whole-aircraft NDAA approval is implied.")
    st.info("Catalog specifications describe candidate hardware. Calibration, map accuracy, motion-estimation accuracy and confidence coverage remain integration assumptions requiring validation. Changing a control does not change a vendor specification.")
    st.dataframe(pd.DataFrame([{"Role": c["role"], "Make": c["make"], "Model": c["model"],
        "Published performance": c["performance"], "NDAA evidence": c["status"]} for c in CATALOG]), hide_index=True, width="stretch")
    for sensor in CATALOG:
        with st.expander(f"{sensor['role']} · {sensor['make']} {sensor['model']}"):
            st.write(sensor['performance'])
            st.write(f"**NDAA evidence:** {sensor['status']}")
            st.write(f"**Model relationship / limits:** {sensor['limitation']}")
            st.markdown(f"[Manufacturer source]({sensor['source']})")
    if scenario.lidar_max_m > 100:
        st.warning("Selected range exceeds the SF20/HA reference's 100 m envelope. This is a custom range assumption, not that sensor's capability.")
    if scenario.thermal_image_width > 1280 or scenario.thermal_hfov_deg != 32:
        st.warning("Selected thermal resolution or optics differ from the referenced Boson SX8 SKU. Treat those settings as a custom, unverified configuration.")
    st.subheader("Every model input and its current value")
    inventory = pd.DataFrame(input_inventory(scenario))
    st.dataframe(inventory, hide_index=True, width="stretch")
    st.download_button("Download current input-to-sensor mapping", inventory.to_csv(index=False), "input_sensor_mapping.csv", "text/csv")
    st.caption("Field names match scenario JSON. Mission and weather controls have no sensor make/model; map, calibration, timing and algorithm budgets are labeled separately. Medium INS remains a generic profile, not a VN-110E acceptance specification. Temperature drift, mass and power are not explicitly propagated.")

with st.container(border=True):
    st.subheader("From navigation to a safe landing")
    st.write("Explore AutoLand to see how the same camera, thermal/IR, inertial, and ranging sensor types can support safe landing-site selection, descent, approach, and landing. Study how local observations could tighten aircraft positioning toward centimeter-scale tolerances near the landing surface.")
    st.caption("Centimeter-scale positioning is a research objective; achievable tolerance depends on sensor configuration, calibration, visibility, and validation. This link opens a separate simulator and does not transfer the current scenario.")
    st.link_button("Open AutoLand simulator ↗", "https://alands.streamlit.app/")

st.caption("Navigation uncertainty simulator · Engineering sensitivity prototype")
