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
