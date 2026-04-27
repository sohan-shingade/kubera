from pathlib import Path

CSS = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "static" / "css" / "components.css"


def test_idle_class_dims_ember_and_brightens_scanline():
    t = CSS.read_text()
    assert "body.idle" in t
    assert "body.idle #idle-tagline" in t
    assert "body.idle #ember" in t


def test_hot_class_intensifies_motion():
    t = CSS.read_text()
    assert "body.hot" in t
    assert "body.hot #ember" in t


def test_active_is_default_class_with_explicit_rule():
    t = CSS.read_text()
    assert "body.active" in t


def test_panel_pulse_is_data_pulse_attribute():
    # Default pulse animates with --cyan; tone variants override animation-name.
    t = CSS.read_text()
    assert "[data-pulse]" in t
    assert '[data-pulse="loss"]' in t
    assert '[data-pulse="amber"]' in t


def test_reduced_motion_strips_body_mode_animations():
    t = CSS.read_text()
    # The reduced-motion block must override at least the body.hot ticker
    # animation. We check for the @media + the body.hot rule together.
    assert "prefers-reduced-motion: reduce" in t
    # Scan around the reduced-motion block for body.hot ticker handling
    block = t.split("prefers-reduced-motion: reduce")[-1]
    assert "body.hot" in block or ".ticker-row" in block
