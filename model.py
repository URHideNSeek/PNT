"""Illustrative covariance and sensor-availability model. SI units internally."""
from dataclasses import asdict, dataclass, replace
from math import exp, pi, radians, sqrt, tan

import numpy as np
import pandas as pd

MODEL_VERSION = "0.1.0-assumptions"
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
    map_sigma_m: float = 3.0
    map_interval_s: float = 10.0
    fix_cutoff_s: float = 0.0
    quality_threshold: float = 0.20
    visual_velocity_sigma: float = 0.10
    radar_velocity_sigma: float = 0.15
    lidar_max_m: float = 120.0
    hfov_deg: float = 70.0
    image_width: int = 1280
    exposure_ms: float = 2.0
    thermal_contrast: float = 0.7
    map_fault_m: float = 0.0
    gps_fault_m: float = 100.0
    target_tolerance_m: float = 10.0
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
    visible_q = terrain * illumination * visible_transmission * (1 - .55 * rain) * (1 - .7 * snow)
    visible_q *= window * cover * resolution / sqrt(1 + smear**2)
    visible_q *= .85 if s.overcast else 1.0
    thermal_q = terrain * s.thermal_contrast * thermal_transmission * (1 - .4 * rain) * (1 - .55 * snow)
    thermal_q *= window * (.7 if s.ground_snow else 1.0) * min(1.0, resolution * .65)
    thermal_q /= sqrt(1 + (.5 * smear)**2)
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
    quality = {r["Source"]: r["Quality index"] / 100 for r in rows}
    snow_match = .3 if s.ground_snow != s.reference_snow else 1.0
    image_match_q = max(quality["Visible cameras"], quality["Thermal camera"] if s.thermal_reference else 0) * snow_match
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


def simulate(s):
    if s.altitude_m <= 0 or s.visibility_m <= 0 or s.elapsed_s <= 0:
        raise ValueError("Altitude, visibility, and elapsed time must be positive")
    rows, qualities, smear = sensor_observations(s)
    profile = INS_PROFILES[s.ins_profile]
    accel, gyro, arw = (s.accel_bias_ug, s.gyro_bias_dph, s.gyro_arw) if s.ins_profile == "Custom" else profile
    initial = [s.initial_position_m, s.initial_velocity_mps, accel * 9.80665e-6, radians(s.initial_tilt_deg), radians(gyro) / 3600]
    covariance = np.diag(np.square(initial))
    vertical = np.diag([s.initial_position_m**2, s.initial_velocity_mps**2])
    # A 2-second maximum step supports event timing without large covariance jumps.
    steps = max(1, int(np.ceil(s.elapsed_s / 2)))
    dt = s.elapsed_s / steps
    f = np.eye(5)
    f[0, 1], f[0, 2], f[0, 3] = dt, .5 * dt**2, .5 * 9.80665 * dt**2
    f[1, 2], f[1, 3] = dt, 9.80665 * dt
    f[0, 4], f[1, 4], f[3, 4] = 9.80665 * dt**3 / 6, 9.80665 * dt**2 / 2, dt
    q = np.diag([0.0, .03**2 * dt, (accel * 9.80665e-6 * .01)**2 * dt, 0.0, 0.0])
    tilt_noise = np.array([9.80665 * dt**2 / 6, 9.80665 * dt / 2, 0, 1, 0])
    q += np.outer(tilt_noise, tilt_noise) * (radians(arw) / 60)**2 * dt
    if not s.ins:
        # Constant-velocity fallback with intentionally large unmeasured-acceleration noise.
        f[:, 2:] = 0
        q = np.diag([.25 * 1.5**2 * dt**4, 1.5**2 * dt**2, 0, 0, 0])
    fv = np.array([[1.0, dt], [0.0, 1.0]])
    qv = .15**2 * np.array([[dt**4 / 4, dt**3 / 2], [dt**3 / 2, dt**2]])
    velocity_choices = []
    for source, sigma in [("Visible cameras", s.visual_velocity_sigma), ("Thermal camera", s.visual_velocity_sigma * 1.5), ("Radar", s.radar_velocity_sigma)]:
        if qualities[source] >= s.quality_threshold:
            velocity_choices.append((sigma / qualities[source], source))
    velocity_choice = min(velocity_choices) if velocity_choices else None
    history, events = [], []
    last_absolute = 0.0
    last_map = -s.map_interval_s
    absolute_floor = s.initial_position_m
    latest_fix = "Initial alignment"
    gps_state = "Unavailable"
    for step in range(steps + 1):
        t = step * dt
        if step:
            covariance = f @ covariance @ f.T + q
            vertical = fv @ vertical @ fv.T + qv
        if velocity_choice:
            covariance, _ = measurement_update(covariance, 1, velocity_choice[0]**2)
        candidates = []
        gps_present = s.gps != "Unavailable" and (s.gps != "Outage after launch" or t < s.gps_outage_s)
        gps_state = "Unavailable"
        if gps_present:
            residual = s.gps_fault_m if s.gps == "Misleading position" else 0.0
            _, accepted = measurement_update(covariance, 0, 1.5**2, residual)
            gps_state = "Accepted" if accepted else "Rejected by residual gate"
            if accepted:
                candidates.append((1.5**2, .8, "GNSS", residual))
            if step == 0 or step == steps:
                events.append({"Time (s)": round(t, 2), "Source": "GNSS", "Decision": gps_state, "Injected residual (m)": residual})
        map_due = t - last_map >= s.map_interval_s - 1e-8
        within_cutoff = t <= s.elapsed_s - s.fix_cutoff_s + 1e-8
        if s.map_available and qualities["Georeferenced image match"] >= s.quality_threshold and map_due and within_cutoff:
            last_map = t
            variance = (max(.15, s.ground_sample_m * 2) / qualities["Georeferenced image match"])**2 + s.map_sigma_m**2
            _, accepted = measurement_update(covariance, 0, variance, s.map_fault_m)
            events.append({"Time (s)": round(t, 2), "Source": "Image map match", "Decision": "Accepted" if accepted else "Rejected by residual gate", "Injected residual (m)": s.map_fault_m})
            if accepted:
                candidates.append((variance, s.map_sigma_m, "Image map match", s.map_fault_m))
        if candidates:
            # One absolute update per step avoids treating image/GNSS estimates as independent votes.
            variance, floor, latest_fix, residual = min(candidates)
            covariance, _ = measurement_update(covariance, 0, variance, residual)
            absolute_floor = floor
            covariance[0, 0] = max(covariance[0, 0], floor**2)
            last_absolute = t
        if s.barometer:
            vertical, _ = measurement_update(vertical, 0, 2.0**2)
            vertical[0, 0] = max(vertical[0, 0], 1.5**2)
        if qualities["LiDAR altimeter"] >= s.quality_threshold:
            # 1 m floor represents uncertain surface elevation relative to the global datum.
            vertical, _ = measurement_update(vertical, 0, (.15 / qualities["LiDAR altimeter"])**2 + 1.0)
            vertical[0, 0] = max(vertical[0, 0], 1.0)
        gap = t - last_absolute
        odometry_reserve = 0.0
        if velocity_choice:
            odometry_reserve = .005 * s.speed_mps * gap / max(.15, qualities[velocity_choice[1]])
        sigma = sqrt(max(0, covariance[0, 0]) + odometry_reserve**2)
        radius = sqrt(-2 * np.log(.05)) * sigma
        vertical_95 = 1.95996398454 * sqrt(max(0, vertical[0, 0]))
        history.append({"Time (s)": round(t, 3), "Distance (mi)": s.speed_mps * t / 1609.344,
                        "Horizontal 95% radius (m)": radius, "Vertical 95% half-width (m)": vertical_95,
                        "Seconds since absolute fix": gap})
    h = pd.DataFrame(history)
    end = h.iloc[-1]
    rows.append({"Source": "GNSS", "Quality index": 100.0 if gps_state == "Accepted" else 0.0,
                 "Status": gps_state, "Contribution / reason": s.gps})
    probability = -np.expm1(-s.target_tolerance_m**2 / (2 * sigma**2))
    faults_accepted = [e for e in events if e["Injected residual (m)"] and e["Decision"] == "Accepted"]
    # An accepted fault invalidates the zero-mean uncertainty model. Avoid presenting false assurance.
    credible = not faults_accepted
    return {"history": h, "sensors": pd.DataFrame(rows), "events": pd.DataFrame(events),
            "radius_m": float(end["Horizontal 95% radius (m)"]), "vertical_m": float(end["Vertical 95% half-width (m)"]),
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
                       "Relative motion": result["velocity_source"], "No accepted injected fault": result["credible"]})
    return pd.DataFrame(output)
