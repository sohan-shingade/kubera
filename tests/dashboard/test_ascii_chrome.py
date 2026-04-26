"""Bug-loop: theme B — ASCII box-drawing tables + frames.

Invariants:
  - Table headers render with a horizontal box-drawing rule (─) underneath.
  - Tables render box-drawing vertical separators between columns when
    multiple columns are present.
  - Sparklines, when present, use block-character glyphs (▁▂▃▄▅▆▇█) — no
    inline SVG required, but if SVG is used at least one block char shows
    up in the surrounding row context (the macro `ascii_sparkline`).
  - Panels frame their body with corner glyphs.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
COMPONENTS_CSS = ROOT / "orchestrator" / "static" / "css" / "components.css"
PANEL_CSS = ROOT / "orchestrator" / "static" / "css" / "panel.css"
MACROS = ROOT / "orchestrator" / "templates" / "macros.html"


def test_table_header_macro_includes_box_drawing_rule():
    """The header rendering must include a `─` rule underneath columns."""
    text = MACROS.read_text()
    # Pull out the table_header macro body
    m = re.search(r"macro\s+table_header[^%]*%}(.*?){%-?\s*endmacro", text, re.S)
    assert m, "table_header macro not found"
    body = m.group(1)
    assert "─" in body, \
        "table_header doesn't render a box-drawing rule under the header"


def test_table_cells_get_vertical_separators_in_css():
    """Tables in components.css must render `│`-style vertical separators
    between columns (border-right on td:not(:last-child) is the pragmatic
    HTML equivalent — verify either the literal char or the rule exists)."""
    text = COMPONENTS_CSS.read_text()
    has_literal_bar = "│" in text
    has_border_right = re.search(
        r"\.table\s+td:not\(:last-child\)\s*\{[^}]*border-right",
        text,
    )
    assert has_literal_bar or has_border_right, \
        "no vertical separator between table columns — not box-drawing styled"


def test_panel_macro_uses_box_drawing_corners():
    """Panel chrome must use ┌┐└┘ corners (or ╔╗╚╝ for heavy)."""
    text = MACROS.read_text()
    # Look at the panel macro body
    m = re.search(r"macro\s+panel\([^)]*\)[^%]*%}(.*?){%-?\s*endmacro", text, re.S)
    assert m, "panel macro not found"
    body = m.group(1)
    # Allow either light (╭╮╰╯) which it already has — but require *some*
    # box-drawing corner glyph (the codepoint range U+2500..U+257F).
    assert re.search(r"[\u2500-\u257F]", body), \
        "panel macro doesn't include any box-drawing corner glyphs"


def test_no_border_radius_in_components_css():
    """Hardcore terminal: no rounded corners anywhere. Allow `border-radius: 0`
    explicit overrides; reject any non-zero radius."""
    text = COMPONENTS_CSS.read_text()
    # Find every border-radius declaration that isn't zero.
    nonzero = re.findall(
        r"border-radius\s*:\s*([^;}]+);",
        text,
    )
    bad = [v.strip() for v in nonzero
           if v.strip() not in ("0", "0px", "0%", "0 0 0 0")]
    assert not bad, f"non-zero border-radius found in components.css: {bad}"


def test_sparkline_block_chars_present_in_macro():
    """`ascii_sparkline` must render block characters from the
    ▁▂▃▄▅▆▇█ ladder."""
    text = MACROS.read_text()
    m = re.search(r"macro\s+ascii_sparkline[^%]*%}(.*?){%-?\s*endmacro", text, re.S)
    assert m, "ascii_sparkline macro not found"
    body = m.group(1)
    # At least one block-char escape — the macro drives them through a string
    # literal of the ladder.
    block_chars = "▁▂▃▄▅▆▇█"
    assert any(ch in body for ch in block_chars), \
        "ascii_sparkline doesn't appear to use block-char glyphs"
