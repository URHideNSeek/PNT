from dataclasses import replace
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model import Scenario, measurement_update, sensor_observations, simulate
from scene import views


def test_gnss_bounds_uncertainty_and_preserves_floor():
    denied = simulate(Scenario(map_available=False, visible=False, thermal=False))
    aided = simulate(Scenario(gps="Available", map_available=False, visible=False, thermal=False))
    assert aided["radius_m"] < denied["radius_m"]
    assert aided["radius_m"] >= 2.4477 * .8


def test_map_registration_cannot_average_away():
    result = simulate(Scenario(map_sigma_m=3, map_interval_s=2))
    assert result["radius_m"] >= 2.4477 * 3


def test_weather_and_snow_degrade_camera_quality():
    clear = sensor_observations(Scenario())[1]["Visible cameras"]
    scores = [sensor_observations(Scenario(rain=level))[1]["Visible cameras"] for level in ["None", "Low", "Medium", "High"]]
    assert scores == sorted(scores, reverse=True)
    assert sensor_observations(Scenario(lighting="Night unlit"))[1]["Visible cameras"] < clear
    match = sensor_observations(Scenario(ground_snow=True, reference_snow=True))[1]["Georeferenced image match"]
    mismatch = sensor_observations(Scenario(ground_snow=True, reference_snow=False))[1]["Georeferenced image match"]
    assert mismatch < match


def test_thermal_reference_is_required_for_thermal_absolute_fix():
    scenario = Scenario(lighting="Night unlit", visible=False)
    no_reference = simulate(scenario)
    reference = simulate(replace(scenario, thermal_reference=True))
    assert no_reference["last_fix"] == "Initial alignment"
    assert reference["last_fix"] == "Image map match"
    assert reference["radius_m"] < no_reference["radius_m"]


def test_lidar_only_aids_height_and_obeys_range():
    s = Scenario(visible=False, thermal=False, map_available=False, barometer=False, elapsed_s=60)
    with_range = simulate(s)
    without_range = simulate(replace(s, lidar=False))
    assert with_range["radius_m"] == without_range["radius_m"]
    assert with_range["vertical_m"] < without_range["vertical_m"]
    out_of_range = simulate(replace(s, altitude_ft=1000))
    assert out_of_range["qualities"]["LiDAR altimeter"] == 0


def test_fault_gate_and_accepted_fault_invalidate_assurance():
    p = np.eye(4)
    updated, accepted = measurement_update(p, 0, 1, 100)
    assert not accepted
    assert np.array_equal(p, updated)
    fault = simulate(Scenario(gps="Misleading position", gps_fault_m=.2, map_available=False))
    assert not fault["credible"]
    assert fault["within_tolerance"] is None


def test_loss_of_final_fix_and_worse_ins_increase_uncertainty():
    normal = simulate(Scenario())
    cutoff = simulate(Scenario(fix_cutoff_s=120))
    assert cutoff["radius_m"] > normal["radius_m"]
    unaided = Scenario(visible=False, thermal=False, map_available=False)
    low = simulate(replace(unaided, ins_profile="Lower drift assumption"))
    high = simulate(replace(unaided, ins_profile="Higher drift assumption"))
    assert high["radius_m"] > low["radius_m"]


@pytest.mark.parametrize("lighting", ["Day", "Night unlit"])
@pytest.mark.parametrize("rain", ["None", "Low", "Medium", "High"])
@pytest.mark.parametrize("snow", ["None", "Low", "Medium", "High"])
@pytest.mark.parametrize("ins", [True, False])
def test_conditions_remain_finite(lighting, rain, snow, ins):
    s = Scenario(lighting=lighting, rain=rain, snow=snow, ins=ins, ground_snow=True,
                 altitude_ft=1000, radar=True, elapsed_s=30)
    result = simulate(s)
    assert np.isfinite(result["history"].select_dtypes("number")).all().all()
    assert 0 <= result["within_tolerance"] <= 1
    assert result["radius_m"] > 0


def test_rendering_is_reproducible_and_changes_with_conditions():
    s = Scenario()
    r = simulate(s)
    a = views(s, r)
    b = views(s, r)
    dark = views(replace(s, lighting="Night unlit"), r)
    assert a["Visible forward"].tobytes() == b["Visible forward"].tobytes()
    assert a["Visible forward"].tobytes() != dark["Visible forward"].tobytes()
    assert all(i.size == (960, 540) for k, i in a.items() if k != "Camera layers")
    assert all(i.size == (960, 540) for camera in a["Camera layers"].values() for i in camera.values())


def test_bad_fix_between_endpoints_is_logged_and_invalidates_assurance():
    result = simulate(Scenario(gps="Misleading position", gps_fault_m=20, map_available=False,
                               visible=False, thermal=False, elapsed_s=120))
    events = result["events"]
    assert len(events) == 61
    assert events.iloc[0]["Decision"] == "Rejected by residual gate"
    assert (events["Decision"] == "Accepted").any()
    assert not result["credible"]
    assert not result["history"].iloc[-1]["Assurance valid"]


def test_unused_fault_candidate_does_not_invalidate_selected_solution():
    result = simulate(Scenario(gps="Available", map_fault_m=.1, elapsed_s=30, map_sigma_m=3, map_interval_s=2))
    map_events = result["events"].query("Source == 'Georeferenced image match'")
    assert (map_events["Decision"] == "Eligible, not selected").all()
    assert result["credible"]


def test_bad_measurement_floor_cannot_increase_prior_uncertainty():
    from model import floored_update
    covariance = np.eye(5)
    updated = floored_update(covariance, 0, 10000, 100)
    assert updated[0, 0] <= covariance[0, 0]
    assert np.linalg.eigvalsh(updated).min() >= 0


def test_map_updates_occur_at_exact_odd_interval():
    result = simulate(Scenario(map_interval_s=3, elapsed_s=17))
    assert result["events"]["Time (s)"].tolist() == [0, 3, 6, 9, 12, 15]
    assert result["last_fix_age_s"] == 2


def test_no_ins_ignores_inactive_custom_profile_parameters():
    s = Scenario(ins=False, ins_profile="Custom", elapsed_s=30)
    original = simulate(s)
    changed = simulate(replace(s, accel_bias_ug=1000, gyro_bias_dph=100,
                               gyro_arw=5, initial_tilt_deg=5))
    assert np.array_equal(original["history"].to_numpy(), changed["history"].to_numpy())


def test_quality_outputs_retain_full_precision():
    s = Scenario(exposure_ms=2)
    a = sensor_observations(s)[1]["Visible cameras"]
    b = sensor_observations(replace(s, exposure_ms=2.0001))[1]["Visible cameras"]
    assert a != b


def test_rendered_resolution_exposure_and_disabled_sensor_outputs():
    s = Scenario()
    base = views(s, simulate(s))
    low = replace(s, image_width=640)
    low_views = views(low, simulate(low))
    assert base["Visible forward"].tobytes() != low_views["Visible forward"].tobytes()
    exposed = replace(s, exposure_ms=20, speed_mph=0)
    short = replace(exposed, exposure_ms=2)
    assert views(exposed, simulate(exposed))["Visible forward"].tobytes() != views(short, simulate(short))["Visible forward"].tobytes()
    off = replace(s, visible=False, thermal=False)
    disabled = views(off, simulate(off))
    assert (np.asarray(disabled["Visible downward"]) == [14, 31, 48]).all(axis=2).mean() > .99
    assert base["Visible downward"].tobytes() != disabled["Visible downward"].tobytes()
    thermal = replace(s, visible=False)
    thermal_layers = views(thermal, simulate(thermal))
    assert thermal_layers["Edge features"].tobytes() != disabled["Edge features"].tobytes()


def test_disabled_map_controls_do_not_change_propagation():
    s = Scenario(map_available=False, visible=False, thermal=False, elapsed_s=17)
    before = simulate(s)
    after = simulate(replace(s, map_interval_s=3, map_sigma_m=50, fix_cutoff_s=10, map_fault_m=20))
    assert np.array_equal(before["history"].to_numpy(), after["history"].to_numpy())


def test_propagation_is_invariant_to_splitting_time_step():
    from model import propagation_matrices
    s = Scenario()
    f, q = propagation_matrices(s, 2, 18, .14)
    half_f, half_q = propagation_matrices(s, 1, 18, .14)
    assert np.allclose(f, half_f @ half_f)
    assert np.allclose(q, half_f @ half_q @ half_f.T + half_q)


def test_peak_bounds_include_pre_update_growth():
    s = Scenario(elapsed_s=40, map_interval_s=5, range_interval_s=2)
    r = simulate(s)
    assert r['settled_horizontal_m'] >= r['radius_m']
    assert r['settled_vertical_m'] >= r['vertical_m']
    at_fix = r['peak_history'].query('`Time (s)` == 40')
    assert at_fix.iloc[0]['Phase'] == 'Before update'
    assert at_fix.iloc[-1]['Phase'] == 'After update'
    assert at_fix.iloc[0]['Vertical 95% half-width (m)'] > at_fix.iloc[-1]['Vertical 95% half-width (m)']


def test_new_accuracy_budgets_increase_uncertainty():
    from dataclasses import replace
    s = Scenario(elapsed_s=40)
    base = simulate(s)
    for field in ['camera_calibration_sigma_m','attitude_sigma_deg','timing_sigma_s','map_latency_s']:
        assert simulate(replace(s, **{field:1.0}))['radius_m'] > base['radius_m']
    for field in ['range_sigma_m','height_datum_sigma_m','range_calibration_sigma_m']:
        assert simulate(replace(s, **{field:1.0}))['vertical_m'] > base['vertical_m']


def test_new_range_budget_can_meet_half_meter():
    r = simulate(Scenario(elapsed_s=40,range_interval_s=.5))
    assert r['settled_vertical_m'] < .5


def test_camera_layer_geometry_modality_and_disabled_inputs():
    s = Scenario(elapsed_s=2)
    layers = views(s, simulate(s))['Camera layers']
    assert layers['Forward visible']['Source image'].tobytes() != layers['Downward visible']['Source image'].tobytes()
    assert layers['Forward visible']['Scene labels'].tobytes() != layers['Downward visible']['Scene labels'].tobytes()
    assert layers['Forward visible']['Edge features'].tobytes() != layers['Forward thermal']['Edge features'].tobytes()
    s = replace(s, visible=False)
    layers = views(s, simulate(s))['Camera layers']
    disabled = layers['Forward visible']
    assert disabled['Source image'].tobytes() == disabled['Scene labels'].tobytes()
    assert layers['Forward thermal']['Source image'].tobytes() != disabled['Source image'].tobytes()


def test_separate_thermal_sampling_and_geometry():
    s=Scenario(elapsed_s=10,visible=False,thermal=True,thermal_reference=True,
               thermal_image_width=1280,thermal_hfov_deg=32,thermal_exposure_ms=2)
    before=simulate(s)
    independent=simulate(replace(s,image_width=640,hfov_deg=110,exposure_ms=20))
    assert before['radius_m'] == independent['radius_m']
    assert before['qualities']['Thermal camera'] == independent['qualities']['Thermal camera']
    degraded=simulate(replace(s,thermal_image_width=320))
    assert degraded['qualities']['Thermal camera'] < before['qualities']['Thermal camera']
    layers=views(s,before)['Camera layers']
    changed=views(replace(s,hfov_deg=110),independent)['Camera layers']
    assert layers['Forward thermal']['Source image'].tobytes() == changed['Forward thermal']['Source image'].tobytes()
