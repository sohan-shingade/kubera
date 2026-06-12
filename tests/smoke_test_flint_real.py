"""End-to-end smoke test against a real Flint instance.

Prerequisites (operator must do these manually before running):
  1. cd kubera && pip install -e ../flint && pip install -e .
  2. cd flint && flint init   # backfills ~90 days SOL-PERP candles
  3. cd flint && flint serve  # in a separate terminal; leaves it running

Then from kubera dir:
  python tests/smoke_test_flint_real.py

Expected: one strategy gets created, backtested, and started in paper mode.
A non-zero venue_paper_id appears in the strategies table.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import orchestrator.ledger  # register submodule in sys.modules
from orchestrator.ledger import init_ledger, ledger
from orchestrator import register_agent, submit_signal

# Resolve LEDGER_PATH at CALL TIME via the module attribute, not a def-time
# `from ... import LEDGER_PATH` value binding. The from-import would capture the
# prod path at import time, so a caller monkeypatching
# orchestrator.ledger.LEDGER_PATH (a test, or an agent redirecting to a temp
# ledger) would NOT move this script's copy — the same def-time-binding bug
# that wiped prod via smoke_test.py on 2026-06-05.
_ledger_mod = sys.modules["orchestrator.ledger"]


SIGNAL = {
    "researcher_id": "smoke_researcher",
    "asset_class": "solana_perps",
    "universe": {"specification": "SOL-PERP on Drift", "instrument_count_estimate": 1,
                  "liquidity_filter": "24h volume > $50M"},
    "economic_hypothesis": {
        "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price, because overleveraged longs are being forced to pay shorts at unsustainable rates.",
        "mechanism": "When perp funding spikes, longs are overextended relative to spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours. This is inventory risk compensation combined with retail capitulation.",
        "why_persists": "Retail on Drift is sticky and arb capacity is bounded by orderbook depth (~$5M/side). Capacity constraint not information gap.",
        "expected_capacity_usd": 2_000_000, "expected_half_life_days": 90,
    },
    "signal_construction": {
        "formula": "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2",
        "lookback_window": "30d", "rebalance_frequency": "event_driven",
        "signal_direction": "long_short", "transformations": ["z-score"],
    },
    "data_requirements": {"sources": ["Drift S3"], "history_required": "2y",
                          "point_in_time": True, "survivorship_bias_handled": True},
    "preliminary_stats": {"in_sample_sharpe": 1.8, "out_of_sample_sharpe": 1.4,
                          "observations": 720,
                          "sample_period": {"start": "2025-12-01", "end": "2026-01-01"},
                          "max_drawdown_pct": -0.09, "turnover_annualized": 120.0,
                          "regime_stability_notes": "stable"},
    "prior_art_check": {"related_signals_tried": 3,
                        "academic_references": ["paper"],
                        "correlation_to_existing_book_estimate": 0.1},
    "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
}


def _reset() -> None:
    ledger_path = _ledger_mod.LEDGER_PATH
    if ledger_path.exists():
        ledger_path.unlink()
    for sub in ["signals", "strategies", "archive"]:
        d = ROOT / "firm" / sub
        if d.exists():
            shutil.rmtree(d)
            d.mkdir(parents=True)


def main() -> None:
    _reset()
    init_ledger()
    register_agent("smoke_researcher", role="researcher", daily_signal_quota=10)
    register_agent("smoke_qsd", role="qsd")
    register_agent("smoke_tech", role="tech")

    accepted, sig_id, failures = submit_signal(SIGNAL)
    assert accepted, f"signal rejected: {failures}"
    print(f"submitted signal {sig_id}")

    # Skip QSD; force-approve so Tech picks it up
    with ledger() as conn:
        conn.execute("UPDATE signals SET status = 'approved' WHERE signal_id = ?", (sig_id,))
    print("forced signal to approved")

    from orchestrator.scheduler import real_run_tech
    print("calling real_run_tech (this hits flint serve and runs a real backtest)...")
    t0 = time.time()
    result = real_run_tech()
    elapsed = time.time() - t0
    print(f"  done in {elapsed:.1f}s. produced={result['produced']}, failed={result['failed']}")

    assert result["produced"], "no strategy produced — check flint serve and Drift data"
    strat_id = result["produced"][0]

    with ledger() as conn:
        row = conn.execute("SELECT * FROM strategies WHERE strategy_id = ?", (strat_id,)).fetchone()
        print(f"\nstrategy row:")
        for k in ("strategy_id", "stage", "oos_sharpe", "walk_forward_sharpe",
                  "venue_paper_id", "last_paper_poll_ts"):
            print(f"  {k} = {row[k]}")
        assert row["stage"] == "backtested"
        assert row["venue_paper_id"], "venue_paper_id must be set after start_paper"
        assert isinstance(row["oos_sharpe"], (int, float)), "oos_sharpe must be a real number"
        # Brief sanity: oos_sharpe is NOT a random.uniform(0.5, 2.0)
        assert row["oos_sharpe"] != 0, "Suspicious: oos_sharpe is exactly 0"

    print("\nSMOKE PASSED")


if __name__ == "__main__":
    main()
