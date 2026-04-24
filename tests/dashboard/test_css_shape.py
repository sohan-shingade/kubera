from pathlib import Path
CSS = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "static" / "css"
VENDOR = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "static" / "vendor"

def test_panel_css_defines_standard_and_heavy_variants():
    t = (CSS / "panel.css").read_text()
    assert ".panel" in t
    assert ".panel--heavy" in t
    # title notch renders via a pseudo element in the top border
    assert "::before" in t or "::after" in t

def test_component_css_covers_every_primitive():
    t = (CSS / "components.css").read_text()
    for sel in [".stat", ".stage-pill", ".status-dot",
                ".ticker-row", ".progress--block", ".progress--ember",
                ".ascii-flow", ".sparkline", ".drawer", ".modal",
                ".kbd", ".table"]:
        assert sel in t, f"missing selector: {sel}"

def test_vendor_libs_present():
    for f in ["htmx.min.js", "chart.umd.min.js", "chartjs-adapter-date-fns.js"]:
        p = VENDOR / f
        assert p.exists() and p.stat().st_size > 1024, f"vendor lib missing or truncated: {p}"
