"""Bug-loop regression: signal drawer must render hypothesis text from the
on-disk signal.json when the payload column is empty.

Discovered 2026-04-25 alongside the missing-payload-on-submit fix: legacy
signals submitted before that fix have empty payload columns. Their on-disk
firm/signals/<sig_id>/signal.json is the only source of the rich hypothesis
text. The drawer template renders payload.universe / payload.economic_hypothesis
/ etc — without a fallback, the entire body of those drawers is blank.

Invariant being restored: when signals.payload is empty, signal_drawer
reads firm/signals/<sig_id>/signal.json and uses its contents as `payload`.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from orchestrator.ledger import insert_signal, seed_test_parents


def _write_signal_json(firm_root: Path, signal_id: str, body: dict) -> None:
    d = firm_root / "signals" / signal_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "signal.json").write_text(json.dumps(body))


def test_signal_drawer_falls_back_to_on_disk_signal_json(
    client, fixture_ledger, monkeypatch, tmp_path
):
    """Empty payload column + on-disk signal.json → drawer renders the disk content."""
    # Create a signal row with EMPTY payload (mimics legacy submitted rows).
    seed_test_parents(fixture_ledger, researcher_id="researcher_alice")
    sig_id = "sig_legacy42"
    con = sqlite3.connect(fixture_ledger)
    con.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status, payload) "
        "VALUES (?, ?, ?, ?, ?, ?, NULL)",
        (sig_id, "researcher_alice", "2026-04-25T00:00:00Z", "crypto_perps",
         f"firm/signals/{sig_id}/signal.json", "submitted"),
    )
    con.commit()

    # Place a signal.json on disk under firm/signals/<sig_id>/.
    firm_root = tmp_path / "firm-disk"
    _write_signal_json(firm_root, sig_id, {
        "universe": {
            "specification": "ETH-PERP on Hyperliquid",
            "venues": ["hyperliquid"],
        },
        "economic_hypothesis": {
            "mechanism": "Distinctive-mechanism-text-12345 — funding mean reversion",
            "persistence": "8-hour cycle",
        },
        "signal_construction": {
            "signal_logic": "z-score over 30-day funding",
            "trigger_conditions": "|z| > 2",
            "holding_period_hours": 8,
        },
    })

    # Point the partials route's FIRM_ROOT at the on-disk dir we just built.
    import orchestrator.routes.partials as P
    monkeypatch.setattr(P, "FIRM_ROOT", firm_root, raising=False)

    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    assert sig_id in body, "drawer didn't render at all"
    assert "ETH-PERP on Hyperliquid" in body, \
        "drawer missed the universe section — on-disk fallback is not wired"
    assert "Distinctive-mechanism-text-12345" in body, \
        "drawer missed the hypothesis mechanism — on-disk fallback is not wired"
    assert "z-score over 30-day funding" in body, \
        "drawer missed the construction signal_logic"
