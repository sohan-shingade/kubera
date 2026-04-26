"""Bug-loop: theme A — single-color phosphor.

Invariant: tokens.css and rendered pages contain a single foreground
hue (phosphor green) plus grayscale neutrals. Any cyan/magenta/amber/violet
hex left over is a regression.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TOKENS_CSS = ROOT / "orchestrator" / "static" / "css" / "tokens.css"
COMPONENTS_CSS = ROOT / "orchestrator" / "static" / "css" / "components.css"

# Hex values that the cyan+magenta theme used.
FORBIDDEN_HEX = [
    "#5fffd7",   # cyan
    "#3acba8",   # cyan-dim
    "#ff5f87",   # magenta / loss
    "#c83a64",   # magenta-dim
    "#ffd75f",   # lemon / pending
    "#b48cff",   # violet
    "#e8a849",   # legacy amber
    "#f06ad6",   # legacy magenta literal
]


def test_tokens_css_strips_old_palette():
    """tokens.css must not carry any of the old multi-hue values."""
    text = TOKENS_CSS.read_text().lower()
    found = [h for h in FORBIDDEN_HEX if h in text]
    assert not found, f"old palette hexes still in tokens.css: {found}"


def test_tokens_css_declares_phosphor():
    """A `--phosphor` token (with concrete value, not just an alias)."""
    text = TOKENS_CSS.read_text()
    m = re.search(r"--phosphor\s*:\s*#([0-9a-fA-F]{3,8})\s*;", text)
    assert m, "tokens.css must declare --phosphor: #<concrete>;"


def test_no_forbidden_hex_in_components_css():
    text = COMPONENTS_CSS.read_text().lower()
    found = [h for h in FORBIDDEN_HEX if h in text]
    assert not found, f"components.css still references old palette: {found}"


def test_stage_pill_renders_as_bracketed_text(client, fixture_ledger):
    """Stage pills should be [PAPER_TRADING]-style bracketed labels, not
    colored chips with background fills."""
    from orchestrator.ledger import seed_test_parents
    seed_test_parents(fixture_ledger, researcher_id="r_p", signal_id="sig_p",
                      strategy_id="strat_p")
    body = client.get("/partials/strategy/strat_p").get_data(as_text=True)
    assert "[" in body and "BACKTESTED" in body.upper(), \
        "stage pill is not in bracketed-text form"


def test_num_tone_uses_glyphs_not_hue(client, fixture_ledger):
    """Gain/loss must be conveyed via ▲/▼ glyphs (or brightness) — not by
    a distinct hue. Drawer should render a glyph for non-zero PnL."""
    from orchestrator.ledger import seed_test_parents, promote_strategy_stage
    import sqlite3
    seed_test_parents(fixture_ledger, researcher_id="r_n", signal_id="sig_n",
                      strategy_id="strat_n")
    promote_strategy_stage(fixture_ledger, "strat_n", "paper_trading", "paper_trading", "auto")
    sqlite3.connect(fixture_ledger).execute(
        "UPDATE strategies SET paper_pnl_usd=527 WHERE strategy_id='strat_n'"
    ).connection.commit()
    body = client.get("/partials/strategy/strat_n").get_data(as_text=True)
    # Either ▲/▼ glyphs or +/- explicit signs — not just color
    assert ("▲" in body or "▼" in body or "+527" in body), \
        "PnL has no glyph/sign; relies on color alone"
