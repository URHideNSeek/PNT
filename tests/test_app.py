import sys
from pathlib import Path
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_normal_entry_and_environment_controls():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=40).run()
    assert not app.exception
    assert len(app.metric) == 4
    default_radius = app.metric[0].value
    app.selectbox(key="lighting").select("Night unlit")
    app.selectbox(key="rain").select("High")
    app.selectbox(key="snow").select("Medium")
    app.checkbox(key="ground_snow").check()
    app.slider(key="altitude").set_value(1000)
    app.run()
    assert not app.exception
    assert app.metric[0].value != default_radius
    app.selectbox(key="gps").select("Available").run()
    assert not app.exception
    assert float(app.metric[0].value.split()[0]) < 10
    app.checkbox(key="ins").uncheck()
    app.slider(key="speed").set_value(0)
    app.run()
    assert not app.exception


def test_main_page_tolerance_sliders():
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=40).run()
    assert not any(w.key in ('tolerance', 'vertical_tolerance') for w in app.sidebar.slider)
    baseline = app.session_state['current_result']
    for value in (0.1, 10.0):
        app.slider(key='tolerance').set_value(value)
        app.slider(key='vertical_tolerance').set_value(value).run()
        assert not app.exception
        result = app.session_state['current_result']
        assert result['radius_m'] == baseline['radius_m']
        assert result['vertical_m'] == baseline['vertical_m']
        assert app.session_state['current_scenario']['vertical_tolerance_m'] == value
        if value == 0.1:
            assert result['within_vertical_tolerance'] < .95
            assert any('NO, IN THIS MODEL' in w.value for w in app.warning)
        else:
            assert result['within_vertical_tolerance'] > .95
            assert any('YES, IN THIS MODEL' in w.value for w in app.success)


def test_optimized_preset_buttons():
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=60).run()
    for label, light in [('Apply daylight baseline','Day'),('Apply nighttime baseline','Night unlit')]:
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception
        s=app.session_state['current_scenario']
        r=app.session_state['current_result']
        assert s['lighting'] == light
        assert s['target_tolerance_m'] == (1 if light == 'Day' else 1.5) and s['vertical_tolerance_m'] == .5
        assert r['settled_horizontal_m'] < s['target_tolerance_m'] and r['settled_vertical_m'] < .5
        if light != 'Day':
            assert s['thermal_reference'] and s['thermal_image_width'] == 1280


def test_processing_camera_selector_and_disabled_source():
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=60).run()
    for camera in ['Forward visible','Downward visible','Forward thermal','Downward thermal (simulated viewpoint)']:
        app.selectbox(key='processing_camera').select(camera).run()
        assert not app.exception
        assert any(f'Selected source: {camera}.' in c.value for c in app.caption)
    app.checkbox(key='visible').uncheck()
    app.selectbox(key='processing_camera').select('Forward visible').run()
    assert not app.exception
    assert any('Selected camera is disabled' in c.value for c in app.info)
    app.selectbox(key='processing_camera').select('Forward thermal').run()
    assert not app.exception
    assert not any('Selected camera is disabled' in c.value for c in app.info)


def test_sensor_tab_defaults_and_full_input_inventory():
    from sensor_reference import DAY_BASELINE, NIGHT_BASELINE, input_inventory, CATALOG
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=60).run()
    assert not app.exception
    assert app.session_state['current_scenario'] == DAY_BASELINE.to_dict()
    assert any(t.label == 'Sensors & input assumptions' for t in app.tabs)
    rows = input_inventory(DAY_BASELINE)
    assert {r['Input'] for r in rows} == set(DAY_BASELINE.to_dict())
    assert any(c['model']=='SF20/HA' and '848' in c['status'] for c in CATALOG)
    assert all('not verified' in c['status'] for c in CATALOG if c['make'] in ['Basler','VectorNav'])
    next(b for b in app.button if b.label=='Apply nighttime baseline').click().run()
    assert not app.exception
    assert app.session_state['current_scenario'] == NIGHT_BASELINE.to_dict()
