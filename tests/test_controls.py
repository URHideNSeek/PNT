"""Every user input is exercised through Streamlit's normal widget entry point."""
from pathlib import Path
import sys

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model import Scenario, simulate

WIDGET_TYPES = ("slider", "select_slider", "selectbox", "checkbox", "number_input")


def widget(app, key):
    matches = [item for kind in WIDGET_TYPES for item in getattr(app, kind) if item.key == key]
    assert len(matches) == 1, f"Expected one widget for {key}"
    return matches[0]


def change(app, key, value):
    item = widget(app, key)
    assert not item.disabled, f"{key} unexpectedly disabled"
    item.set_value(value)
    app.run()
    assert not app.exception, [item.message for item in app.exception]
    scenario = app.session_state["current_scenario"]
    result = app.session_state["current_result"]
    fresh = simulate(Scenario(**scenario))
    assert result["radius_m"] == fresh["radius_m"]
    assert result["vertical_m"] == fresh["vertical_m"]
    return scenario, result


def start(settings=None):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    for key, value in (settings or {}).items():
        change(app, key, value)
    return app


def quality(result, source="Visible cameras"):
    return result["qualities"][source]


# Every entry includes a numerical or source-use expectation, beyond widget state changes.
CASES = [
    ("speed", 60, {}, "faster"),
    ("altitude", 1500, {"lidar_max":120.}, "higher"),
    ("distance", 10., {}, "longer"),
    ("progress", 50, {}, "shorter"),
    ("environment", "Open field", {}, "visible_quality_down"),
    ("lighting", "Night unlit", {}, "visible_quality_down"),
    ("overcast", True, {}, "visible_quality_down"),
    ("visibility", 100, {}, "visible_quality_down"),
    ("rain", "High", {}, "visible_quality_down"),
    ("snow", "High", {}, "visible_quality_down"),
    ("ground_snow", True, {}, "visible_quality_down"),
    ("wet_window", True, {}, "visible_quality_down"),
    ("gps", "Available", {"map_available":False}, "gps"),
    ("ins", False, {"visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("profile", "Higher drift assumption", {"visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("visible", False, {}, "camera_off"),
    ("thermal", False, {"visible":False}, "thermal_off"),
    ("radar", True, {"visible":False,"thermal":False}, "radar_on"),
    ("lidar", False, {}, "vertical_up"),
    ("barometer", False, {"lidar":False}, "vertical_up"),
    ("map_available", False, {}, "map_off"),
    ("thermal_reference", True, {"visible":False}, "thermal_map"),
    ("reference_snow", True, {"ground_snow":True}, "snow_match"),
    ("map_sigma", 30., {}, "radius_up"),
    ("map_interval", 31, {}, "map_interval"),
    ("cutoff", 120, {}, "fix_gap"),
    ("threshold", .8, {"overcast":True}, "quality_gate"),
    ("tolerance", .5, {}, "tolerance"),
    ("vertical_tolerance", .1, {}, "vertical_tolerance"),
    ("image_width", 640, {}, "sampling"),
    ("fov", 30, {}, "sampling"),
    ("exposure", 20., {}, "exposure"),
    ("thermal_image_width", 320, {"visible":False,"thermal_reference":True}, "thermal_quality_down"),
    ("thermal_fov", 110, {"visible":False,"thermal_reference":True}, "thermal_quality_down"),
    ("thermal_exposure", 40., {"visible":False,"thermal_reference":True}, "thermal_quality_down"),
    ("thermal_contrast", .1, {"visible":False,"thermal_reference":True}, "thermal_contrast"),
    ("lidar_max", 50., {}, "lidar_range"),
    ("visual_velocity", 1., {"map_available":False}, "radius_up"),
    ("radar_velocity", 1., {"visible":False,"thermal":False,"radar":True}, "radius_up"),
    ("range_sigma", .5, {}, "vertical_up"),
    ("height_datum", .5, {}, "vertical_up"),
    ("range_calibration", .5, {}, "vertical_up"),
    ("camera_calibration", .5, {}, "radius_up"),
    ("attitude_accuracy", .5, {}, "radius_up"),
    ("timing_accuracy", .1, {}, "radius_up"),
    ("map_latency", 1., {}, "radius_up"),
    ("motion_interval", 5., {"map_available":False}, "radius_up"),
    ("range_interval", 5., {"progress":99}, "vertical_up"),
    ("position", 10., {"visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("velocity", 1., {"visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("tilt", .5, {"visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("accel", 500., {"profile":"Custom","visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("gyro", 20., {"profile":"Custom","visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("arw", 2., {"profile":"Custom","visible":False,"thermal":False,"map_available":False}, "radius_up"),
    ("map_fault", 100., {}, "map_fault"),
    ("gps_fault", .1, {"gps":"Misleading position","map_available":False}, "accepted_fault"),
    ("hover_duration", 900, {"speed":0,"visible":False,"thermal":False,"map_available":False}, "hover"),
    ("outage", 300., {"gps":"Outage after launch","map_available":False}, "outage"),
]


@pytest.mark.parametrize("key,value,settings,expectation", CASES, ids=[row[0] for row in CASES])
def test_each_input_effect(key, value, settings, expectation):
    app = start(settings)
    before_s = app.session_state["current_scenario"]
    before = app.session_state["current_result"]
    after_s, after = change(app, key, value)
    if expectation == "radius_up":
        assert after["radius_m"] > before["radius_m"]
    elif expectation == "vertical_up":
        assert after["vertical_m"] > before["vertical_m"]
        assert after["radius_m"] == before["radius_m"]
    elif expectation == "visible_quality_down":
        assert quality(after) < quality(before)
    elif expectation == "faster":
        assert after_s["elapsed_s"] == before_s["elapsed_s"] / 2
        assert after["smear_px"] > before["smear_px"]
    elif expectation == "higher":
        assert quality(after) < quality(before)
        assert quality(after, "LiDAR altimeter") == 0
    elif expectation == "longer":
        assert after_s["elapsed_s"] == before_s["elapsed_s"] * 2
        assert np.isclose(after["history"].iloc[-1]["Distance (mi)"], 10)
    elif expectation == "shorter":
        assert after_s["elapsed_s"] == before_s["elapsed_s"] / 2
    elif expectation == "gps":
        assert after["radius_m"] < before["radius_m"]
        assert after["last_fix"] == "GNSS"
    elif expectation == "camera_off":
        assert quality(after) == 0
        assert after["velocity_source"] != "Visible cameras"
    elif expectation == "thermal_off":
        assert quality(after, "Thermal camera") == 0
        assert after["velocity_source"] == "None"
    elif expectation == "radar_on":
        assert after["velocity_source"] == "Radar"
        assert after["radius_m"] < before["radius_m"]
    elif expectation == "map_off":
        assert quality(after, "Georeferenced image match") == 0
        assert after["last_fix"] == "Initial alignment"
        assert after["radius_m"] > before["radius_m"]
    elif expectation == "thermal_map":
        assert after["last_fix"] == "Image map match"
        assert after["radius_m"] < before["radius_m"]
    elif expectation == "snow_match":
        assert quality(after, "Georeferenced image match") > quality(before, "Georeferenced image match")
    elif expectation == "map_interval":
        accepted = after["events"].query("Source == 'Georeferenced image match' and Decision == 'Accepted'")
        assert np.allclose(np.diff(accepted["Time (s)"]), 31)
        assert after["last_fix_age_s"] == 11
    elif expectation == "fix_gap":
        assert after["last_fix_age_s"] == 120
        assert after["radius_m"] > before["radius_m"]
    elif expectation == "quality_gate":
        assert after["velocity_source"] == "None"
        assert after["last_fix"] == "Initial alignment"
    elif expectation == "vertical_tolerance":
        assert after["within_vertical_tolerance"] < before["within_vertical_tolerance"]
        assert after["vertical_m"] == before["vertical_m"]
    elif expectation == "tolerance":
        assert after["within_tolerance"] < before["within_tolerance"]
        assert after["radius_m"] == before["radius_m"]
    elif expectation == "sampling":
        assert after["smear_px"] != before["smear_px"]
        assert quality(after) < quality(before)
    elif expectation == "exposure":
        assert after["smear_px"] > before["smear_px"]
        assert quality(after) < quality(before)
    elif expectation == "thermal_quality_down":
        assert quality(after, "Thermal camera") < quality(before, "Thermal camera")
    elif expectation == "thermal_contrast":
        assert quality(after, "Thermal camera") < quality(before, "Thermal camera")
        assert after["last_fix"] == "Initial alignment"
    elif expectation == "lidar_range":
        assert quality(after, "LiDAR altimeter") == 0
        assert after["vertical_m"] > before["vertical_m"]
    elif expectation == "map_fault":
        assert not after["events"].equals(before["events"])
        assert (after["events"]["Injected residual (m)"] == 100).any()
    elif expectation == "accepted_fault":
        assert not after["credible"]
        assert after["within_tolerance"] is None
    elif expectation == "hover":
        assert after["history"].iloc[-1]["Distance (mi)"] == 0
        assert after_s["elapsed_s"] == 900
        assert after["radius_m"] > before["radius_m"]
    elif expectation == "outage":
        assert after["last_fix_age_s"] < before["last_fix_age_s"]
        assert after["radius_m"] < before["radius_m"]
    else:
        raise AssertionError(f"Missing expectation for {key}")


def test_every_input_is_covered_and_contextual_controls_are_disabled():
    app = start()
    keys = {w.key for kind in WIDGET_TYPES for w in getattr(app, kind)}
    change(app, "speed", 0)
    keys |= {w.key for kind in WIDGET_TYPES for w in getattr(app, kind)}
    assert widget(app, "distance").disabled
    change(app, "gps", "Outage after launch")
    keys |= {w.key for kind in WIDGET_TYPES for w in getattr(app, kind)}
    assert keys - {"processing_camera"} == {row[0] for row in CASES}
    assert widget(app, "accel").disabled
    assert widget(app, "gyro").disabled
    assert widget(app, "arw").disabled
    assert widget(app, "radar_velocity").disabled
    assert widget(app, "gps_fault").disabled
    change(app, "profile", "Custom")
    assert not widget(app, "accel").disabled
    change(app, "ins", False)
    assert widget(app, "profile").disabled
    assert widget(app, "tilt").disabled
    change(app, "map_available", False)
    for key in ["map_sigma","map_interval","cutoff","map_fault","reference_snow","thermal_reference"]:
        assert widget(app, key).disabled
    change(app, "visible", False)
    change(app, "thermal", False)
    for key in ["image_width","fov","exposure","visual_velocity","thermal_contrast"]:
        assert widget(app, key).disabled


def test_all_weather_menu_levels_and_endpoint_combinations():
    app = start()
    for key in ["rain", "snow"]:
        qualities = []
        for level in ["None", "Low", "Medium", "High"]:
            _, result = change(app, key, level)
            qualities.append(quality(result))
        assert all(a > b for a, b in zip(qualities, qualities[1:]))
        change(app, key, "None")
    for mode in ["Day", "Dusk", "Night lit", "Night unlit"]:
        change(app, "lighting", mode)
    for mode in ["Available", "Outage after launch", "Misleading position", "Unavailable"]:
        change(app, "gps", mode)
    for profile in ["Lower drift assumption", "Medium drift assumption", "Higher drift assumption", "Custom"]:
        change(app, "profile", profile)
    for terrain in ["Urban", "Suburban", "Built rural", "Open field"]:
        change(app, "environment", terrain)
    for width in [640,1280,1920,3840]:
        change(app, "image_width", width)
    for key,value in [("altitude",20),("fov",30),("exposure",40.),("visibility",50),
                      ("speed",80),("ground_snow",True),("rain","High"),("snow","High"),("radar",True)]:
        _, result = change(app, key, value)
        assert np.isfinite(result["radius_m"])
        assert np.isfinite(result["vertical_m"])


def test_cutoff_clamps_when_horizon_shrinks():
    app = start()
    change(app, "cutoff", 600)
    scenario, result = change(app, "progress", 1)
    assert scenario["fix_cutoff_s"] <= scenario["elapsed_s"]
    assert result["last_fix_age_s"] <= scenario["elapsed_s"]


def test_cache_keys_include_model_version():
    import ast
    tree = ast.parse((ROOT / "app.py").read_text())
    cached_functions = {node.name: node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name in ("calculate", "render")}
    assert set(cached_functions) == {"calculate", "render"}
    for node in cached_functions.values():
        assert "model_version" in [argument.arg for argument in node.args.args]
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id in cached_functions]
    assert len(calls) == 2
    for call in calls:
        assert any(isinstance(argument, ast.Name) and argument.id == "MODEL_VERSION" for argument in call.args)
