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

def test_ticker_row_tone_and_content(env):
    html = _render(env,
      "{{ m.ticker_row('12:47:01','qsd_so','approved','sig_a8f','phosphor') }}")
    assert 'data-tone="phosphor"' in html
    assert "12:47:01" in html and "qsd_so" in html and "sig_a8f" in html

def test_progress_bar_block_uses_block_characters(env):
    html = _render(env, "{{ m.progress_bar(3, 10, style='block') }}")
    # 3/10 → roughly 2-3 filled blocks of 10
    assert any(ch in html for ch in "▁▂▃▄▅▆▇█")

def test_progress_bar_ember_uses_inline_style_width(env):
    html = _render(env, "{{ m.progress_bar(70, 100, style='ember') }}")
    assert "progress--ember" in html
    assert "--progress: 70%" in html

def test_ascii_flow_renders_every_stage_with_count(env):
    counts = {"backtested":12,"paper_trading":4,"live_simulated":2,
              "live_pending_signoff":1,"live_real":1,"paused":0,"killed":3}
    html = _render(env, f"{{{{ m.ascii_flow({counts!r}) }}}}")
    for stage, n in counts.items():
        assert f'data-stage="{stage}"' in html
        assert f">{n}<" in html
    assert "ascii-flow__stage--livereal" in html
    assert "ascii-flow__stage--pending" in html

def test_sparkline_renders_svg_polyline(env):
    html = _render(env, "{{ m.sparkline([1,2,3,2,4,5,3], height=16) }}")
    assert "<svg" in html and "polyline" in html and "height=\"16\"" in html

def test_table_header_and_row(env):
    html = _render(env,
      "{{ m.table_header(['Name','Stage','PnL']) }}"
      "{{ m.table_row(['str_x','paper_trading','+42']) }}")
    assert "<th" in html and ">Name<" in html
    assert "<td" in html and ">str_x<" in html


def test_ascii_sparkline_renders_block_characters(env):
    html = _render(env, "{{ m.ascii_sparkline([1,2,3,4,5,6,7,8]) }}")
    assert "sparkline-ascii" in html
    assert any(ch in html for ch in "▁▂▃▄▅▆▇█")


def test_ascii_sparkline_empty_renders_dashes(env):
    html = _render(env, "{{ m.ascii_sparkline([]) }}")
    assert "sparkline-ascii--empty" in html


def test_ascii_bar_pipeline_renders_seven_stages(env):
    counts = {"backtested":12,"paper_trading":4,"live_simulated":2,
              "live_pending_signoff":1,"live_real":1,"paused":0,"killed":3}
    html = _render(env, "{{ m.ascii_bar_pipeline(" + repr(counts) + ") }}")
    for stage in counts:
        assert f'data-stage="{stage}"' in html
    assert "pipeline-bars__stage--pending"  in html
    assert "pipeline-bars__stage--livereal" in html
    assert "pipeline-bars__stage--killed"   in html
