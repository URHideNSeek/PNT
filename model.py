"""Illustrative covariance and sensor-availability model. SI units internally."""
from dataclasses import asdict, dataclass, replace
from math import erf, exp, radians, sqrt, tan

import numpy as np
import pandas as pd

MODEL_VERSION = "0.3.0-commercial-references"
LEVELS = {"None": 0.0, "Low": 0.25, "Medium": 0.6, "High": 1.0}
# These are generic sensitivity profiles, not vendor performance predictions.
INS_PROFILES = {
    "Lower drift assumption": (10.0, 0.6, 0.12),
    "Medium drift assumption": (18.0, 1.5, 0.14),
    "Higher drift assumption": (100.0, 8.0, 0.3),
    "Custom": (18.0, 1.5, 0.14),
}


@dataclass(frozen=True)
class Scenario:
    speed_mph: float = 30.0
    altitude_ft: float = 300.0
    distance_miles: float = 5.0
    elapsed_s: float = 600.0
    environment: str = "Suburban"
    lighting: str = "Day"
    visibility_m: float = 5000.0
    overcast: bool = False
    rain: str = "None"
    snow: str = "None"
    ground_snow: bool = False
    reference_snow: bool = False
    wet_window: bool = False
    visible: bool = True
    thermal: bool = True
    radar: bool = False
    lidar: bool = True
    barometer: bool = True
    ins: bool = True
    gps: str = "Unavailable"
    gps_outage_s: float = 0.0
    ins_profile: str = "Medium drift assumption"
    accel_bias_ug: float = 18.0
    gyro_bias_dph: float = 1.5
    gyro_arw: float = 0.14
    initial_position_m: float = 1.0
    initial_velocity_mps: float = 0.1
    initial_tilt_deg: float = 0.05
    map_available: bool = True
    thermal_reference: bool = False
    map_sigma_m: float = .15
    map_interval_s: float = 1.0
    fix_cutoff_s: float = 0.0
    quality_threshold: float = 0.20
    visual_velocity_sigma: float = 0.10
    radar_velocity_sigma: float = 0.15
    lidar_max_m: float = 120.0
    hfov_deg: float = 70.0
    image_width: int = 1280
    exposure_ms: float = 2.0
    thermal_image_width: int | None = None
    thermal_hfov_deg: float | None = None
    thermal_exposure_ms: float | None = None
    thermal_contrast: float = 0.7
    map_fault_m: float = 0.0
    gps_fault_m: float = 100.0
    target_tolerance_m: float = 10.0
    vertical_tolerance_m: float = 10.0
    range_sigma_m: float = .10
    height_datum_sigma_m: float = .10
    range_calibration_sigma_m: float = .03
    camera_calibration_sigma_m: float = .03
    attitude_sigma_deg: float = .01
    timing_sigma_s: float = .005
    map_latency_s: float = .10
    motion_interval_s: float = .5
    range_interval_s: float = .5
    seed: int = 42

    @property
    def altitude_m(self):
        return self.altitude_ft * 0.3048

    @property
    def speed_mps(self):
        return self.speed_mph * 0.44704

    @property
    def ground_sample_m(self):
        return 2 * self.altitude_m * tan(radians(self.hfov_deg / 2)) / self.image_width

    @property
    def thermal_ground_sample_m(self):
        return 2 * self.altitude_m * tan(radians((self.thermal_hfov_deg or self.hfov_deg) / 2)) / (self.thermal_image_width or self.image_width)

    def to_dict(self):
        return asdict(self)


def sensor_observations(s):
    """Quality is an assumed observability index, never detection probability."""
    rain, snow = LEVELS[s.rain], LEVELS[s.snow]
    slant = s.altitude_m * 1.5
    visible_transmission = exp(-3.912 * slant / s.visibility_m)
    # Thermal/radar weather factors below are editable-model heuristics.
    thermal_transmission = exp(-2.0 * slant / s.visibility_m)
    terrain = {"Urban": 0.85, "Suburban": 0.95, "Built rural": 0.7, "Open field": 0.35}[s.environment]
    illumination = {"Day": 1.0, "Dusk": 0.4, "Night lit": 0.16, "Night unlit": 0.018}[s.lighting]
    smear = s.speed_mps * s.exposure_ms / 1000 / s.ground_sample_m
    resolution = min(1.0, 0.12 / s.ground_sample_m)
    window = 0.45 if s.wet_window else 1.0
    cover = 0.60 if s.ground_snow else 1.0
    exposure_signal = illumination * s.exposure_ms / 2
    illumination = min(1.0, exposure_signal) / max(1.0, exposure_signal)
    visible_q = terrain * illumination * visible_transmission * (1 - .55 * rain) * (1 - .7 * snow)
    visible_q *= window * cover * resolution / sqrt(1 + smear**2)
    visible_q *= .85 if s.overcast else 1.0
    thermal_smear = s.speed_mps * (s.thermal_exposure_ms if s.thermal_exposure_ms is not None else s.exposure_ms) / 1000 / s.thermal_ground_sample_m
    thermal_resolution = min(1.0, .12 / s.thermal_ground_sample_m)
    thermal_q = terrain * s.thermal_contrast * thermal_transmission * (1 - .4 * rain) * (1 - .55 * snow)
    thermal_q *= window * (.7 if s.ground_snow else 1.0) * min(1.0, thermal_resolution * .65)
    thermal_q /= sqrt(1 + (.5 * thermal_smear)**2)
    radar_q = terrain * (1 - .25 * rain) * (1 - .18 * snow) * min(1.0, 200 / s.altitude_m)
    lidar_q = exp(-3.912 * s.altitude_m / s.visibility_m) * (1 - .65 * rain) * (1 - .75 * snow) * window
    if s.altitude_m > s.lidar_max_m:
        lidar_q = 0.0
    values = [
        ("Visible cameras", s.visible, visible_q, "Relative motion + image match"),
        ("Thermal camera", s.thermal, thermal_q, "Relative motion + compatible reference match"),
        ("Radar", s.radar, radar_q, "Relative velocity; transmits"),
        ("LiDAR altimeter", s.lidar, lidar_q, "Range to observed surface"),
        ("Barometer", s.barometer, .8, "Pressure height; datum uncertainty"),
        ("INS / IMU", s.ins, 1.0, "State propagation; drift profile applies"),
    ]
    rows = []
    for name, enabled, quality, role in values:
        quality = float(np.clip(quality, 0, 1)) if enabled else 0.0
        status = "Disabled" if not enabled else "Accepted" if quality >= s.quality_threshold else "Rejected"
        reason = "Below assumed quality threshold" if status == "Rejected" else role
        if name == "LiDAR altimeter" and enabled and s.altitude_m > s.lidar_max_m:
            reason = "Beyond selected LiDAR range"
        rows.append({"Source": name, "Quality index": round(100 * quality, 1), "Status": status, "Contribution / reason": reason})
    quality = {name: float(np.clip(value, 0, 1)) if enabled else 0.0
               for name, enabled, value, role in values}
    snow_match = .3 if s.ground_snow != s.reference_snow else 1.0
    image_match_q = max(quality["Visible cameras"], quality["Thermal camera"] if s.thermal_reference else 0) * snow_match
    if not s.map_available:
        image_match_q = 0.0
    rows.append({"Source": "Georeferenced image match", "Quality index": round(100 * image_match_q, 1),
                 "Status": "Disabled" if not s.map_available else "Accepted" if image_match_q >= s.quality_threshold else "Rejected",
                 "Contribution / reason": "Shared image family; map uncertainty retained" if image_match_q >= s.quality_threshold else "Reference mismatch or insufficient image quality"})
    quality["Georeferenced image match"] = image_match_q
    return rows, quality, smear


def measurement_update(covariance, component, variance, residual=0.0):
    innovation_variance = covariance[component, component] + variance
    # One-dimensional NIS gate at approximately 3 sigma.
    if residual**2 > 9 * innovation_variance:
        return covariance, False
    gain = covariance[:, component] / innovation_variance
    h = np.zeros((1, len(covariance)))
    h[0, component] = 1
    a = np.eye(len(covariance)) - gain[:, None] @ h
    updated = a @ covariance @ a.T + variance * np.outer(gain, gain)
    return (updated + updated.T) / 2, True


def propagation_matrices(s, dt, accel, arw):
    f = np.eye(5)
    f[0, 1], f[0, 2], f[0, 3] = dt, .5 * dt**2, .5 * 9.80665 * dt**2
    f[1, 2], f[1, 3] = dt, 9.80665 * dt
    f[0, 4], f[1, 4], f[3, 4] = 9.80665 * dt**3 / 6, 9.80665 * dt**2 / 2, dt
    # Integrate continuous process noise exactly so extra observation timestamps
    # cannot change propagation error merely by splitting an integration step.
    acceleration_covariance = np.array([[dt**3 / 3, dt**2 / 2], [dt**2 / 2, dt]])
    q = np.zeros((5, 5))
    q[:2, :2] = .03**2 * acceleration_covariance
    integrated_bias = np.array([
        [dt**5 / 20, dt**4 / 8, dt**3 / 6],
        [dt**4 / 8, dt**3 / 3, dt**2 / 2],
        [dt**3 / 6, dt**2 / 2, dt],
    ])
    q[np.ix_([0, 1, 2], [0, 1, 2])] += integrated_bias * (accel * 9.80665e-6 * .01)**2
    tilt_scale = np.diag([9.80665, 9.80665, 1])
    q[np.ix_([0, 1, 3], [0, 1, 3])] += tilt_scale @ integrated_bias @ tilt_scale * (radians(arw) / 60)**2
    if not s.ins:
        f[:, 2:] = 0
        q = np.zeros((5, 5))
        q[:2, :2] = 1.5**2 * acceleration_covariance
    return f, q


def floored_update(covariance, component, variance, floor):
    """Preserve a conservative repeated-observation floor without worsening the prior."""
    prior_variance = covariance[component, component]
    updated, _ = measurement_update(covariance, component, variance)
    updated[component, component] = max(updated[component, component], min(prior_variance, floor**2))
    return updated


def simulate(s):
    if s.altitude_m <= 0 or s.visibility_m <= 0 or s.elapsed_s <= 0 or s.map_interval_s <= 0:
        raise ValueError("Altitude, visibility, elapsed time, and map interval must be positive")
    rows, qualities, smear = sensor_observations(s)
    profile = INS_PROFILES[s.ins_profile]
    accel, gyro, arw = (s.accel_bias_ug, s.gyro_bias_dph, s.gyro_arw) if s.ins_profile == "Custom" else profile
    initial = [s.initial_position_m, s.initial_velocity_mps, accel * 9.80665e-6,
               radians(s.initial_tilt_deg), radians(gyro) / 3600]
    covariance = np.diag(np.square(initial))
    vertical = np.diag([s.initial_position_m**2, s.initial_velocity_mps**2])
    velocity_choices = []
    for source, sigma in [("Visible cameras", s.visual_velocity_sigma),
                          ("Thermal camera", s.visual_velocity_sigma * 1.5),
                          ("Radar", s.radar_velocity_sigma)]:
        if qualities[source] >= s.quality_threshold:
            velocity_choices.append((sigma / qualities[source], source))
    velocity_choice = min(velocity_choices) if velocity_choices else None

    # Observation cadence stays fixed when the horizon or map-fix interval changes.
    if min(s.motion_interval_s, s.range_interval_s) <= 0 or min(s.range_sigma_m, s.height_datum_sigma_m) <= 0:
        raise ValueError("Observation intervals and range/datum uncertainty must be positive")
    def cadence(interval):
        return set(np.round(np.arange(0, s.elapsed_s + 1e-8, interval), 8).tolist())
    regular_times = cadence(2.0)  # GNSS/barometer cadence retained
    motion_times = cadence(s.motion_interval_s)
    range_times = cadence(s.range_interval_s)
    last_map_time = max(0.0, s.elapsed_s - s.fix_cutoff_s)
    map_times = set()
    if s.map_available and qualities["Georeferenced image match"] >= s.quality_threshold:
        map_times = {t for t in cadence(s.map_interval_s) if t <= last_map_time + 1e-8}
    times = regular_times | motion_times | range_times | map_times | {s.elapsed_s}
    if 0 < s.gps_outage_s < s.elapsed_s and s.gps == "Outage after launch":
        times.add(s.gps_outage_s)
    history, events = [], []
    last_absolute = 0.0
    absolute_floor = s.initial_position_m
    latest_fix = "Initial alignment"
    gps_state = "Unavailable"
    credible = True
    selected_counts = {row["Source"]: 0 for row in rows}
    selected_counts["GNSS"] = 0
    previous_time = 0.0
    peaks = []
    def bounds(t):
        gap = max(0., t - last_absolute)
        reserve = .005 * s.speed_mps * gap / max(.15, qualities[velocity_choice[1]]) if velocity_choice else 0.
        return (sqrt(-2 * np.log(.05)) * sqrt(max(0., covariance[0, 0], absolute_floor**2 if latest_fix != "Initial alignment" else 0.) + reserve**2),
                1.95996398454 * sqrt(max(0., vertical[0, 0])))
    for t in sorted(times):
        dt = t - previous_time
        if dt > 0:
            f, q = propagation_matrices(s, dt, accel, arw)
            covariance = f @ covariance @ f.T + q
            fv = np.array([[1.0, dt], [0.0, 1.0]])
            qv = .15**2 * np.array([[dt**3 / 3, dt**2 / 2], [dt**2 / 2, dt]])
            if not s.ins:
                qv *= 100
            vertical = fv @ vertical @ fv.T + qv
        previous_time = t
        before_h, before_v = bounds(t)
        peaks.append({"Time (s)": t, "Horizontal 95% radius (m)": before_h,
                      "Vertical 95% half-width (m)": before_v, "Phase": "Before update"})
        regular_observation = t in regular_times
        if velocity_choice and t in motion_times:
            covariance, _ = measurement_update(covariance, 1, velocity_choice[0]**2)
            selected_counts[velocity_choice[1]] += 1
        if s.ins and regular_observation:
            selected_counts["INS / IMU"] += 1
        gps_present = s.gps != "Unavailable" and (s.gps != "Outage after launch" or t < s.gps_outage_s)
        if not gps_present:
            gps_state = "Unavailable"
        observations = []
        if gps_present and regular_observation:
            residual = s.gps_fault_m if s.gps == "Misleading position" else 0.0
            observations.append(("GNSS", 1.5**2, .8, residual))
        if s.map_available and qualities["Georeferenced image match"] >= s.quality_threshold and t in map_times:
            thermal_match = s.thermal_reference and qualities["Thermal camera"] > qualities["Visible cameras"]
            match_gsd = s.thermal_ground_sample_m if thermal_match else s.ground_sample_m
            image_sigma = max(.15, match_gsd * 2) / qualities["Georeferenced image match"]
            geometry_sigma = s.altitude_m * radians(s.attitude_sigma_deg)
            # Residual timestamp error and compensated processing age have different effects.
            timing_sigma = s.speed_mps * s.timing_sigma_s
            age_sigma = (velocity_choice[0] * s.map_latency_s if velocity_choice else s.speed_mps * s.map_latency_s)
            variance = (image_sigma**2 + s.map_sigma_m**2 + s.camera_calibration_sigma_m**2
                        + geometry_sigma**2 + timing_sigma**2 + age_sigma**2)
            # Retain observation quality conservatively in the repeated-fix floor.
            observations.append(("Georeferenced image match", variance, sqrt(variance), s.map_fault_m))
        candidates = []
        event_indices = {}
        for source, variance, floor, residual in observations:
            _, accepted = measurement_update(covariance, 0, variance, residual)
            decision = "Eligible, not selected" if accepted else "Rejected by residual gate"
            event_indices[source] = len(events)
            events.append({"Time (s)": round(t, 3), "Source": source, "Decision": decision,
                           "Injected residual (m)": residual,
                           "Gate limit (m)": 3 * sqrt(covariance[0, 0] + variance)})
            if accepted:
                candidates.append((variance, source, floor, residual))
            if source == "GNSS":
                gps_state = decision
        if candidates:
            variance, source, floor, residual = min(candidates)
            covariance = floored_update(covariance, 0, variance, floor)
            events[event_indices[source]]["Decision"] = "Accepted"
            selected_counts[source] += 1
            credible = credible and residual == 0
            if source == "GNSS":
                gps_state = "Accepted"
            absolute_floor = floor
            latest_fix = "Image map match" if source == "Georeferenced image match" else source
            last_absolute = t
        if regular_observation and qualities["Barometer"] >= s.quality_threshold:
            vertical = floored_update(vertical, 0, 2.0**2, 1.5)
            selected_counts["Barometer"] += 1
        if t in range_times and qualities["LiDAR altimeter"] >= s.quality_threshold:
            range_noise = s.range_sigma_m / qualities["LiDAR altimeter"]
            range_variance = range_noise**2 + s.height_datum_sigma_m**2 + s.range_calibration_sigma_m**2
            vertical = floored_update(vertical, 0, range_variance, sqrt(range_variance))
            selected_counts["LiDAR altimeter"] += 1
        gap = t - last_absolute
        odometry_reserve = 0.0
        if velocity_choice:
            odometry_reserve = .005 * s.speed_mps * gap / max(.15, qualities[velocity_choice[1]])
        sigma = sqrt(max(0, covariance[0, 0], absolute_floor**2 if latest_fix != "Initial alignment" else 0.) + odometry_reserve**2)
        radius = sqrt(-2 * np.log(.05)) * sigma
        vertical_95 = 1.95996398454 * sqrt(max(0, vertical[0, 0]))
        history.append({"Time (s)": round(t, 6), "Distance (mi)": s.speed_mps * t / 1609.344,
                        "Horizontal 95% radius (m)": radius, "Vertical 95% half-width (m)": vertical_95,
                        "Seconds since absolute fix": gap, "Assurance valid": credible})
        after_h, after_v = bounds(t)
        peaks.append({"Time (s)": t, "Horizontal 95% radius (m)": after_h,
                      "Vertical 95% half-width (m)": after_v, "Phase": "After update"})
    h = pd.DataFrame(history)
    peak_history = pd.DataFrame(peaks)
    settled = peak_history[peak_history["Time (s)"] >= min(30., s.elapsed_s)]
    end = h.iloc[-1]
    rows.append({"Source": "GNSS", "Quality index": 100.0 if gps_state in ("Accepted", "Eligible, not selected") else 0.0,
                 "Status": gps_state, "Contribution / reason": s.gps})
    for row in rows:
        row["Updates used"] = selected_counts[row["Source"]]
        if row["Source"] != "GNSS" and row["Status"] == "Accepted":
            row["Status"] = "Used" if row["Updates used"] else "Eligible, not selected"
    probability = -np.expm1(-s.target_tolerance_m**2 / (2 * sigma**2))
    return {"history": h, "peak_history": peak_history,
            "worst_horizontal_m": float(peak_history["Horizontal 95% radius (m)"].max()),
            "worst_vertical_m": float(peak_history["Vertical 95% half-width (m)"].max()),
            "settled_horizontal_m": float(settled["Horizontal 95% radius (m)"].max()),
            "settled_vertical_m": float(settled["Vertical 95% half-width (m)"].max()), "sensors": pd.DataFrame(rows), "events": pd.DataFrame(events),
            "radius_m": float(end["Horizontal 95% radius (m)"]), "vertical_m": float(end["Vertical 95% half-width (m)"]),
            "within_vertical_tolerance": erf(s.vertical_tolerance_m / (sqrt(2) * sqrt(vertical[0, 0]))),
            "within_tolerance": float(probability) if credible else None, "credible": credible,
            "velocity_source": velocity_choice[1] if velocity_choice else "None",
            "last_fix": latest_fix, "last_fix_age_s": float(end["Seconds since absolute fix"]),
            "smear_px": smear, "qualities": qualities, "map_floor_m": absolute_floor}


def compare(s):
    cases = {
        "Selected": s,
        "GNSS available": replace(s, gps="Available"),
        "GNSS denied": replace(s, gps="Unavailable"),
        "GNSS denied, no INS": replace(s, gps="Unavailable", ins=False),
        "Inertial only": replace(s, gps="Unavailable", visible=False, thermal=False, radar=False, map_available=False),
    }
    output = []
    for label, scenario in cases.items():
        result = simulate(scenario)
        output.append({"Case": label, "Horizontal 95% radius (m)": result["radius_m"], "Vertical 95% half-width (m)": result["vertical_m"],
                       "Horizontal confidence (%)": 100 * result["within_tolerance"] if result["within_tolerance"] is not None else None,
                       "Vertical confidence (%)": 100 * result["within_vertical_tolerance"],
                       "Horizontal meets 95%": result["credible"] and result["radius_m"] <= scenario.target_tolerance_m,
                       "Vertical meets 95%": result["vertical_m"] <= scenario.vertical_tolerance_m,
                       "Relative motion": result["velocity_source"], "No accepted injected fault": result["credible"]})
    return pd.DataFrame(output)
