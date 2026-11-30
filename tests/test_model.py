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
    fault = simulate(Scenario(gps="Misleading position", gps_fault_m=.2))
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
    assert all(i.size == (960, 540) for i in a.values())
