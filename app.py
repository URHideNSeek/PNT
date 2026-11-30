"""Streamlit entry point for the Unseen Robotics navigation trust simulator."""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from model import INS_PROFILES, LEVELS, MODEL_VERSION, Scenario, compare, simulate
from scene import views

st.set_page_config(page_title="UR Navigation Lab", page_icon="◈", layout="wide")
st.markdown("""<style>
.stApp {background: #f4f7fb;}
h1,h2,h3 {color:#102c47;}
[data-testid="stMetric"] {background:white;border:1px solid #dce5ef;border-radius:12px;padding:16px;}
[data-testid="stSidebar"] {background:#e9eff6;}
.block-container {padding-top:2rem;}
</style>""", unsafe_allow_html=True)

st.caption("UNSEEN ROBOTICS / RESEARCH & ENGINEERING / v0.1.2")
st.title("Navigation trust lab")
st.write("Explore how motion, altitude, light, and weather affect the observations supporting an aircraft's position estimate.")
st.warning("ASSUMPTION MODEL · Sensor quality, weather response, and position bounds are illustrative. Calibrate with measured sensor data before using the results for design acceptance.")

with st.sidebar:
    st.header("Scenario controls")
    with st.expander("Aircraft and mission", expanded=True):
        speed = st.slider("Groundspeed (mph)", 0, 80, 30, key="speed")
        altitude = st.slider("Altitude AGL (ft)", 20, 1500, 300, step=10, key="altitude")
        distance = st.selectbox("Mission distance (statute miles)", [1.0, 5.0, 6.0, 10.0, 12.0], index=1, key="distance", disabled=speed == 0)
        if speed:
            duration = distance / speed * 3600
            st.caption(f"Constant-altitude leg duration · {duration / 60:.1f} min")
        else:
            duration = float(st.slider("Hover duration (s)", 15, 1800, 300, key="hover_duration"))
        progress = st.slider("Mission progress (%)", 1, 100, 100, key="progress")
        elapsed = max(.01, duration * progress / 100)
        environment = st.selectbox("Built environment", ["Suburban", "Urban", "Built rural", "Open field"], key="environment")
    with st.expander("Light and weather", expanded=True):
        lighting = st.selectbox("Illumination", ["Day", "Dusk", "Night lit", "Night unlit"], key="lighting")
        overcast = st.checkbox("Overcast", key="overcast")
        visibility = st.select_slider("Meteorological visibility (m)", [50,100,200,500,1000,2000,5000,10000], value=5000, key="visibility")
        rain = st.selectbox("Rain", list(LEVELS), key="rain")
        snow = st.selectbox("Falling snow", list(LEVELS), key="snow")
        ground_snow = st.checkbox("Snow-covered ground", key="ground_snow")
        wet_window = st.checkbox("Wet / obscured sensor window", key="wet_window")
    with st.expander("Sensors and GPS", expanded=True):
        gps = st.selectbox("GNSS mode", ["Unavailable", "Available", "Outage after launch", "Misleading position"], key="gps")
        outage = st.number_input("GNSS loss after (s)", 0., 20000., 60., step=10., key="outage") if gps == "Outage after launch" else 0.
        ins = st.checkbox("INS / IMU available", True, key="ins")
        profile = st.selectbox("INS accuracy assumption", list(INS_PROFILES), index=1, key="profile", disabled=not ins)
        visible = st.checkbox("Visible forward + downward cameras", True, key="visible")
        thermal = st.checkbox("Thermal / LWIR camera", True, key="thermal")
        radar = st.checkbox("Active radar · transmission enabled", False, key="radar")
        lidar = st.checkbox("Downward LiDAR altimeter", True, key="lidar")
        barometer = st.checkbox("Barometer", True, key="barometer")
    with st.expander("Reference map and trust"):
        map_available = st.checkbox("Georeferenced map available", True, key="map_available")
        thermal_reference = st.checkbox("Compatible thermal reference / validated cross-modal matcher", False, key="thermal_reference", disabled=not map_available or not thermal)
        reference_snow = st.checkbox("Reference imagery also shows snow", False, key="reference_snow", disabled=not map_available)
        map_sigma = st.number_input("Map registration uncertainty, 1σ per axis (m)", .01, 100., 3., step=.5, key="map_sigma", disabled=not map_available)
        map_interval = st.slider("Nominal map-fix interval (s)", 2, 120, 10, key="map_interval", disabled=not map_available)
        cutoff_max = min(600, max(1, int(elapsed)))
        if st.session_state.get("cutoff", 0) > cutoff_max:
            st.session_state["cutoff"] = cutoff_max
        cutoff = st.slider("Withhold map fixes for final (s)", 0, cutoff_max, 0, key="cutoff", disabled=not map_available)
        threshold = st.slider("Minimum assumed quality index", .05, .8, .20, .05, key="threshold")
        tolerance = st.number_input("Required horizontal radius (m)", .01, 5000., 10., step=1., key="tolerance")
    with st.expander("Camera and ranging assumptions"):
        image_width = st.selectbox("Camera width (pixels)", [640,1280,1920,3840], index=1, key="image_width", disabled=not visible and not thermal)
        fov = st.slider("Horizontal field of view (degrees)", 30, 110, 70, key="fov", disabled=not visible and not thermal)
        exposure = st.slider("Exposure / integration time (ms)", .1, 40., 2., .1, key="exposure", disabled=not visible and not thermal)
        thermal_contrast = st.slider("Thermal contrast assumption", .05, 1., .7, .05, key="thermal_contrast", disabled=not thermal)
        lidar_max = st.number_input("Selected LiDAR maximum range (m)", 5., 1000., 120., step=10., key="lidar_max", disabled=not lidar)
        visual_velocity = st.number_input("Visual velocity noise at quality 1, 1σ (m/s)", .01, 5., .1, step=.01, key="visual_velocity", disabled=not visible and not thermal)
        radar_velocity = st.number_input("Radar velocity noise at quality 1, 1σ (m/s)", .01, 5., .15, step=.01, key="radar_velocity", disabled=not radar)
    with st.expander("Initialization and fault injection"):
        position = st.number_input("Initial position uncertainty, 1σ (m)", .01, 100., 1., step=.1, key="position")
        velocity = st.number_input("Initial velocity uncertainty, 1σ (m/s)", .01, 5., .1, step=.01, key="velocity")
        tilt = st.number_input("Initial tilt uncertainty, 1σ (deg)", .001, 5., .05, step=.01, format="%.3f", key="tilt", disabled=not ins)
        accel = st.number_input("Custom accel bias assumption (µg)", 1., 1000., 18., step=1., key="accel", disabled=not ins or profile != "Custom")
        gyro = st.number_input("Custom gyro bias assumption (deg/hr)", .01, 100., 1.5, step=.1, key="gyro", disabled=not ins or profile != "Custom")
        arw = st.number_input("Custom gyro ARW (deg/√hr)", .01, 5., .14, step=.01, key="arw", disabled=not ins or profile != "Custom")
        map_fault = st.number_input("Injected map residual (m)", 0., 1000., 0., step=5., key="map_fault", disabled=not map_available)
        gps_fault = st.number_input("Injected misleading GNSS residual (m)", 0., 1000., 100., step=5., key="gps_fault", disabled=gps != "Misleading position")

scenario = Scenario(speed_mph=speed, altitude_ft=altitude, distance_miles=distance, elapsed_s=elapsed,
    environment=environment, lighting=lighting, visibility_m=visibility, overcast=overcast,
    rain=rain, snow=snow, ground_snow=ground_snow, reference_snow=reference_snow, wet_window=wet_window,
    visible=visible, thermal=thermal, radar=radar, lidar=lidar, barometer=barometer, ins=ins,
    gps=gps, gps_outage_s=outage, ins_profile=profile, accel_bias_ug=accel, gyro_bias_dph=gyro, gyro_arw=arw,
    initial_position_m=position, initial_velocity_mps=velocity, initial_tilt_deg=tilt,
    map_available=map_available, thermal_reference=thermal_reference, map_sigma_m=map_sigma,
    map_interval_s=map_interval, fix_cutoff_s=cutoff, quality_threshold=threshold,
    target_tolerance_m=tolerance, hfov_deg=fov, image_width=image_width, exposure_ms=exposure,
    thermal_contrast=thermal_contrast, lidar_max_m=lidar_max, visual_velocity_sigma=visual_velocity,
    radar_velocity_sigma=radar_velocity, map_fault_m=map_fault, gps_fault_m=gps_fault)

@st.cache_data(show_spinner=False, max_entries=32)
def calculate(s, model_version):
    return simulate(s)

@st.cache_data(show_spinner=False, max_entries=16)
def render(s, qualities, smear, model_version):
    return views(s, {"qualities": qualities, "smear_px": smear})

if not ins:
    st.info("INS disabled · diagnostic case assumes independently supplied metric visual/radar velocity and separate aircraft stabilization. A monocular camera requires a source of metric scale.")
result = calculate(scenario, MODEL_VERSION)
images = render(scenario, result["qualities"], result["smear_px"], MODEL_VERSION)
# Retain the exact normal-entry result for UI regression tests and reproducibility.
st.session_state["current_scenario"] = scenario.to_dict()
st.session_state["current_result"] = result

def distance_label(meters):
    return f"{meters * 100:.2f} cm" if meters < 1 else f"{meters:,.3f} m"

metrics = st.columns(4)
metrics[0].metric("Modeled horizontal 95% radius", distance_label(result["radius_m"]) if result["credible"] else "Unbounded by model")
metrics[1].metric("Modeled vertical 95% ±", distance_label(result["vertical_m"]))
metrics[2].metric("Last absolute fix age", f"{result['last_fix_age_s']:.0f} s")
metrics[3].metric("Within selected radius · model", f"{100 * result['within_tolerance']:.1f}%" if result["within_tolerance"] is not None else "Invalidated")
if profile != "Custom" and ins:
    a_bias, g_bias, random_walk = INS_PROFILES[profile]
    st.caption(f"Effective INS inputs · {a_bias:g} µg accel bias · {g_bias:g} deg/hr gyro bias · {random_walk:g} deg/√hr ARW. Custom fields activate when Custom is selected.")
if not result["credible"]:
    st.error("An injected bad observation passed the residual gate. Position assurance is invalidated for this run. The nominal covariance curve does not bound this accepted fault.")
elif result["radius_m"] > tolerance:
    st.info(f"The modeled radius exceeds the selected {distance_label(tolerance)} requirement. This scenario would fail the illustrative handoff gate.")
else:
    st.success(f"The modeled radius is inside the selected {distance_label(tolerance)} requirement, subject to all displayed assumptions.")
st.caption(f"{elapsed/60:.1f} min elapsed · {speed * elapsed/3600:.2f} mi traveled · constant {altitude} ft AGL · relative aiding: {result['velocity_source']}")

scene_tab, layers_tab, uncertainty_tab, assumptions_tab = st.tabs(["Scene & sensor views", "Image processing layers", "Position & trust", "Assumptions & exports"])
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
    st.subheader("One image, linked evidence layers")
    st.caption("These example layers use the generated scene's known labels. Feature extraction, semantic inference, measured optical flow, and actual map retrieval are future adapters.")
    for names in [("Visible downward", "Edge features"), ("Scene labels", "Candidate tracks")]:
        columns = st.columns(2)
        for column, name in zip(columns, names):
            column.image(images[name], caption=name, width="stretch")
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
        figure.add_trace(go.Scatter(x=result["history"]["Time (s)"]/60, y=result["history"][column], name=column, line={"color":color,"width":3}))
    figure.add_hline(y=tolerance, line_dash="dot", line_color="#d38832", annotation_text="Selected horizontal requirement")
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
- LiDAR constrains vertical position only under the assumed known-surface datum, with a 1 m floor. Barometer uses 2 m observation noise and a 1.5 m floor. Disabling both lets vertical uncertainty grow.
- Without INS, a constant-velocity model assumes 1.5 m/s²/√Hz unmeasured-acceleration noise density. It is a diagnostic comparison; flight control availability is outside this simulator.
- Weather response, scene texture, snow mismatch, thermal contrast, quality threshold, and odometry reserve are unvalidated model coefficients. Night vision and thermal availability are conditional. Rain/snow levels are qualitative, without calibrated mm/hr equivalents.
- Conditions and altitude remain constant over each run. The mission-progress selector changes elapsed propagation and the sampled scene. Climb dynamics, terrain clearance, energy, controller response, and moving-obstacle avoidance are outside this version.
""")
    st.subheader("Sources supporting the architecture")
    st.markdown("""
[VINS-Mono](https://arxiv.org/abs/1708.03852) supports camera–IMU state estimation. [VPAIR](https://arxiv.org/abs/2205.11567) provides an aerial reference-matching benchmark. [Thermal gain calibration](https://ntrs.nasa.gov/citations/20220001567) describes photometric issues relevant to thermal tracking. These sources motivate the structure; the app's weather coefficients are engineering assumptions.
""")
    scenario_json = json.dumps({"model_version": MODEL_VERSION, "scenario": scenario.to_dict()}, indent=2)
    st.download_button("Download scenario JSON", scenario_json, "pnt_scenario.json", "application/json")
    st.download_button("Download uncertainty CSV", result["history"].to_csv(index=False), "pnt_uncertainty.csv", "text/csv")
    st.download_button("Download source quality CSV", result["sensors"].to_csv(index=False), "pnt_source_quality.csv", "text/csv")
    st.download_button("Download trust events CSV", result["events"].to_csv(index=False), "pnt_trust_events.csv", "text/csv")
    st.code(scenario_json, language="json")

st.caption("UR NAVIGATION LAB · Engineering sensitivity prototype · Assumptions remain visible and versioned")
