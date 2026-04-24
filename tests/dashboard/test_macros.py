import pytest
from jinja2 import Environment, FileSystemLoader
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "templates"

@pytest.fixture
def env():
    e = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    e.globals["macros"] = e.get_template("macros.html").module
    return e

def _render(env, source: str) -> str:
    return env.from_string("{% import 'macros.html' as m %}" + source).render()

def test_panel_macro_standard(env):
    html = _render(env, "{% call m.panel('PROMOTION PIPELINE') %}inside{% endcall %}")
    assert 'class="panel"' in html
    assert 'class="panel__title"' in html
    assert "PROMOTION PIPELINE" in html
    assert "inside" in html

def test_panel_macro_heavy(env):
    html = _render(env, "{% call m.panel('SIGNOFF', heavy=True) %}x{% endcall %}")
    assert "panel--heavy" in html

def test_stat_macro_with_tones(env):
    for tone, cls in [("phosphor","stat--phosphor"),("gain","stat--gain"),
                      ("loss","stat--loss"),("pending","stat--pending"),("neutral","stat")]:
        html = _render(env, f"{{{{ m.stat('LABEL', '42', tone='{tone}') }}}}")
        assert cls in html
        assert "42" in html
        assert "LABEL" in html

def test_stage_pill_maps_every_stage(env):
    for stage in ["backtested","paper_trading","live_simulated",
                  "live_pending_signoff","live_real","paused","killed"]:
        html = _render(env, f"{{{{ m.stage_pill('{stage}') }}}}")
        assert f'data-stage="{stage}"' in html
        assert "stage-pill" in html

def test_status_dot_states(env):
    for state in ["active","idle","in_flight","halted"]:
        html = _render(env, f"{{{{ m.status_dot('{state}') }}}}")
        assert f'data-state="{state}"' in html
