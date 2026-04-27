"""Bug-loop: theme C — CRT artifacts (bloom, decay, glitch).

Invariants:
  - body / terminal text has a phosphor text-shadow (bloom)
  - value-flash decay uses phosphor brightness, not red/green hue
  - a `@keyframes phosphor-decay` animation exists for value updates
  - a `@keyframes crt-glitch` exists and is applied (rarely) to row-level
    elements
  - scanlines stylesheet is still loaded (theme A/B didn't break it)
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
COMPONENTS_CSS = ROOT / "orchestrator" / "static" / "css" / "components.css"
SCANLINE_CSS = ROOT / "orchestrator" / "static" / "css" / "scanline.css"


def test_phosphor_decay_keyframe_exists():
    text = COMPONENTS_CSS.read_text()
    assert re.search(r"@keyframes\s+phosphor-decay\b", text), \
        "no @keyframes phosphor-decay — value updates have no CRT decay"


def test_crt_glitch_keyframe_exists():
    text = COMPONENTS_CSS.read_text()
    assert re.search(r"@keyframes\s+crt-glitch\b", text), \
        "no @keyframes crt-glitch — rows have no glitch frame"


def test_value_flash_uses_phosphor_brightness_not_red_green():
    """[data-flash='up'] / [data-flash='down'] backgrounds must use the
    phosphor brightness ladder, not a distinct red/green hue."""
    text = COMPONENTS_CSS.read_text()
    # Find the flash rules / keyframes
    flash_block = re.search(
        r"\[data-flash[^{]*\{[^}]*\}.*?@keyframes\s+flash-down[^}]*\}",
        text, re.S,
    )
    assert flash_block, "value-flash rules missing"
    # Must NOT contain the old loss-magenta literal (255,95,135)
    assert "rgba(255,95,135" not in flash_block.group(0).replace(" ", ""), \
        "flash-down still uses magenta hue — must be phosphor brightness"


def test_terminal_body_has_phosphor_text_shadow():
    """The base body color or .terminal class should include text-shadow
    using the phosphor token, so all foreground glows like phosphor."""
    text = COMPONENTS_CSS.read_text()
    has_body_glow = re.search(
        r"\bbody\s*\{[^}]*text-shadow\s*:[^;]*phosphor",
        text, re.S,
    )
    has_terminal_glow = re.search(
        r"\.(terminal|crt)\s*\{[^}]*text-shadow\s*:[^;]*phosphor",
        text, re.S,
    )
    assert has_body_glow or has_terminal_glow, \
        "no body-level phosphor text-shadow — bloom is missing"


def test_scanlines_still_loaded():
    """Scanlines are the headline CRT effect — verify the stylesheet still
    has the repeating-gradient rule and was not dropped by theme A/B."""
    text = SCANLINE_CSS.read_text()
    assert "repeating-linear-gradient" in text, \
        "scanline stylesheet was emptied (no repeating-linear-gradient)"
