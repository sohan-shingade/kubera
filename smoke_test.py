"""
Smoke test: does the whole orchestrator loop work end-to-end?

Scenario:
1. Init ledger
2. Register a researcher agent
3. Submit a vague-hypothesis signal -> should be auto-rejected
4. Submit a well-specified signal -> should advance to under_review
5. Verify ledger state

SAFE BY DEFAULT. Running `python smoke_test.py` bare creates and uses a
throwaway temp-dir ledger; it never touches the production firm/ledger.db.
Set KUBERA_SMOKE_LEDGER=/path/to/ledger.db to run against a specific path.
There is NO env-var path that lets this script wipe the production ledger —
see tests/test_smoke_test_safety.py and the 2026-06-05 incident.
"""
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# Make the orchestrator package importable
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from orchestrator import (
    register_agent,
    submit_signal,
    pending_qsd_review,
)
# NOTE: import the MODULE, not the LEDGER_PATH value. A
# `from orchestrator.ledger import LEDGER_PATH` would bind the prod path at
# import time, so a caller that monkeypatches orchestrator.ledger.LEDGER_PATH
# (e.g. a test, or an agent trying to redirect to a temp ledger) would NOT
# move this script's copy. That def-time binding is exactly what wiped prod on
# 2026-06-05. We resolve the prod path at call time via _prod_ledger_path().
import orchestrator.ledger  # ensure the submodule is registered in sys.modules
from orchestrator.ledger import init_ledger, ledger
import shutil

# `from .ledger import ledger` in orchestrator/__init__.py shadows the
# `ledger` submodule attribute on the package, so `orchestrator.ledger`
# resolves to the function. Reach the real module object via sys.modules so
# monkeypatching orchestrator.ledger.LEDGER_PATH (which patches THIS object)
# is observed here at call time.
_ledger_mod = sys.modules["orchestrator.ledger"]


def _prod_ledger_path() -> Path:
    """The production ledger default, resolved at CALL TIME from the module
    attribute so a monkeypatched orchestrator.ledger.LEDGER_PATH is honored."""
    return _ledger_mod.LEDGER_PATH


def _resolve_smoke_ledger() -> Path:
    """Pick the ledger this smoke run operates on.

    - KUBERA_SMOKE_LEDGER set -> that path (may be populated; guarded later).
    - unset (the common/bare case) -> a fresh throwaway temp-dir ledger, so
      `python smoke_test.py` is SAFE and useful by default.
    """
    env = os.environ.get("KUBERA_SMOKE_LEDGER")
    if env:
        return Path(env)
    tmp = Path(tempfile.mkdtemp(prefix="kubera_smoke_"))
    return tmp / "ledger.db"


def _same_file(a: Path, b: Path) -> bool:
    """realpath equality (follows symlinks), tolerant of non-existent paths."""
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def _ledger_looks_real(path: Path) -> bool:
    """Heuristic: does this look like a populated production ledger?

    Any strategy row, or > 5 signal rows, qualifies. Missing tables/files
    are NOT real (a half-init'd ledger is fine to reset).
    """
    if not path.exists():
        return False
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.OperationalError:
        return False
    try:
        cur = con.cursor()
        try:
            n_strats = cur.execute("SELECT count(*) FROM strategies").fetchone()[0]
        except sqlite3.OperationalError:
            n_strats = 0
        try:
            n_sigs = cur.execute("SELECT count(*) FROM signals").fetchone()[0]
        except sqlite3.OperationalError:
            n_sigs = 0
        return n_strats > 0 or n_sigs > 5
    finally:
        con.close()


def _backup_ledger(path: Path) -> Path:
    """Write a timestamped backup next to `path` via the sqlite3 backup API.
    Returns the backup path. Used before wiping a populated (non-prod) ledger."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    dst = path.parent / f".pre_smoke_{ts}.bak"
    src_con = sqlite3.connect(str(path))
    dst_con = sqlite3.connect(str(dst))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()
    return dst


def _reset_for_test(ledger_path: Path):
    """Destructive: wipe `ledger_path` and its sibling artifact dirs.

    HARD RULE: never destroys the production ledger. If `ledger_path` resolves
    (realpath, following symlinks) to the production LEDGER_PATH default, this
    REFUSES and exits nonzero — regardless of KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST.
    There is no override path to prod (see 2026-06-05 incident).

    For a populated NON-prod ledger, the operator must confirm via
    KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST=1, and a timestamped backup is written
    first. An empty/missing ledger is always safe to (re)create.
    """
    ledger_path = Path(ledger_path)
    prod = _prod_ledger_path()

    # 1. Absolute refusal: never the production ledger, no override.
    if _same_file(ledger_path, prod):
        raise SystemExit(
            f"refusing to run smoke_test against the production ledger "
            f"({prod}). smoke_test must NEVER destroy firm/ledger.db. "
            "Unset KUBERA_SMOKE_LEDGER (bare run uses a safe temp ledger) or "
            "point it at a throwaway path. There is no override for prod."
        )

    # 2. Populated non-prod ledger: require explicit confirmation + back up.
    if _ledger_looks_real(ledger_path):
        if not os.environ.get("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST"):
            raise SystemExit(
                f"refusing to wipe populated ledger at {ledger_path} — set "
                "KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST=1 to confirm (operator "
                "only; never against firm/ledger.db, which is refused outright)."
            )
        backup = _backup_ledger(ledger_path)
        print(f"backed up populated ledger to {backup} before wipe")

    if ledger_path.exists():
        ledger_path.unlink()
    # Scope the artifact-dir wipe to the ledger's own firm dir, not a
    # hardcoded ROOT/firm — otherwise running against a tmp ledger still nukes
    # the production firm/signals tree.
    firm_dir = ledger_path.parent
    for sub in ["signals", "archive"]:
        d = firm_dir / sub
        if d.exists():
            shutil.rmtree(d)
            d.mkdir(parents=True)

def main(ledger_path: Path):
    ledger_path = Path(ledger_path)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)

    # Repoint the whole orchestrator at this ledger for the duration of the
    # run. register_agent/submit_signal/pending_qsd_review resolve the ledger
    # via the module attribute at call time, and orchestrator.FIRM_ROOT is the
    # artifact dir; pointing both at the temp ledger's parent keeps the run
    # fully isolated from the production firm/ tree.
    import orchestrator as _orch
    _ledger_mod.LEDGER_PATH = ledger_path
    _orch.FIRM_ROOT = ledger_path.parent / "firm"

    init_ledger(path=ledger_path)
    register_agent("researcher_alice", role="researcher", daily_signal_quota=10)

    # ---- Case 1: deliberately vague hypothesis. Should be rejected mechanically.
    bad_signal = {
        "researcher_id": "researcher_alice",
        "asset_class": "us_equities",
        "universe": {
            "specification": "S&P 500",
            "instrument_count_estimate": 500,
            "venues": ["hyperliquid"],
        },
        "economic_hypothesis": {
            "claim": "Stocks with high recent returns tend to keep going up for a while afterwards based on momentum.",
            "mechanism": "The data shows that historically momentum has a significant relationship with future returns, and we observe this pattern emerges clearly across decades of equity market history in the United States.",
            "why_persists": "Some behavioral reasons probably, investors are slow to update beliefs apparently",
            "expected_capacity_usd": 50_000_000,
            "expected_half_life_days": 30,
        },
        "signal_construction": {
            "formula": "rank(returns_12m) - rank(returns_1m)",
            "lookback_window": "12m",
            "rebalance_frequency": "daily",
            "signal_direction": "long_short",
        },
        "data_requirements": {
            "sources": ["YFinance"],
            "history_required": "10y daily",
            "point_in_time": False,
            "survivorship_bias_handled": False,
        },
        "preliminary_stats": {
            "in_sample_sharpe": 1.2,
            "observations": 2520,
            "sample_period": {"start": "2014-01-01", "end": "2024-01-01"},
            "max_drawdown_pct": -0.18,
            "turnover_annualized": 4.0,
            "regime_stability_notes": "Worked well",
        },
        "prior_art_check": {
            "related_signals_tried": 45,
            "academic_references": ["Jegadeesh Titman 1993"],
            "correlation_to_existing_book_estimate": 0.3,
        },
        "cost_budget": {"tokens_used": 12000, "compute_seconds": 45},
    }

    accepted, sig_id_bad, failures_bad = submit_signal(bad_signal)
    print(f"\n=== Case 1: vague hypothesis signal ===")
    print(f"Signal ID: {sig_id_bad}")
    print(f"Accepted for QSD review: {accepted}")
    print(f"Failures ({len(failures_bad)}):")
    for f in failures_bad:
        print(f"  [{f.category}] {f.message}")
        if f.suggested_fix:
            print(f"    fix: {f.suggested_fix}")

    assert not accepted, "Bad signal should have been rejected"
    assert len(failures_bad) >= 1, "Expected at least one failure"
    # Either schema violation (minLength on vague mechanism) or semantic rejection — both are valid kills
    print(f"  -> Rejected on first failure category: {failures_bad[0].category}")

    # ---- Case 2: well-specified signal.
    good_signal = {
        "researcher_id": "researcher_alice",
        "asset_class": "solana_perps",
        "universe": {
            "specification": "SOL-PERP on Hyperliquid",
            "instrument_count_estimate": 1,
            "venues": ["hyperliquid"],
            "liquidity_filter": "24h perp volume > $50M on venue",
        },
        "economic_hypothesis": {
            "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price, because overleveraged longs are being forced to pay shorts at unsustainable rates.",
            "mechanism": (
                "When perp funding spikes, it signals that longs are overextended relative to spot. "
                "Market makers providing liquidity to longs accumulate short inventory and require "
                "compensation via funding to hold it. Historically these spikes resolve as either "
                "(a) retail longs get liquidated on a spot pullback or (b) funding itself makes the "
                "position uneconomic and longs unwind. Both resolutions push mark back toward spot-implied "
                "fair value within 4-12 hours. The specific mechanism is inventory risk compensation for "
                "market makers combined with retail capitulation."
            ),
            "why_persists": (
                "Retail on Drift is sticky — they don't close positions just because funding is expensive, "
                "because they're directionally committed. Professional arbs exist but capacity is limited by "
                "Drift's orderbook depth (~$5M per side) and the 8-hour funding cycle means arbs can't hold "
                "indefinitely. The persistence is a capacity constraint, not an information gap."
            ),
            "expected_capacity_usd": 2_000_000,
            "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (current_funding - mean_30d_funding) / std_30d_funding; signal = -sign(z) if abs(z) > 2 else 0",
            "lookback_window": "30d",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_short",
            "transformations": ["30d rolling z-score", "threshold at |z| > 2"],
        },
        "data_requirements": {
            "sources": ["Drift S3 CSVs historical funding", "Drift Data API live funding"],
            "history_required": "2y 8-hour funding observations",
            "point_in_time": True,
            "survivorship_bias_handled": True,
        },
        "preliminary_stats": {
            "in_sample_sharpe": 1.8,
            "out_of_sample_sharpe": 1.4,
            "observations": 720,
            "sample_period": {"start": "2023-04-01", "end": "2025-04-01"},
            "max_drawdown_pct": -0.09,
            "turnover_annualized": 120.0,
            "regime_stability_notes": "Sharpe degrades in low-vol regimes (<40% annualized BTC vol) but stays positive",
        },
        "prior_art_check": {
            "related_signals_tried": 3,
            "academic_references": ["Makarov/Schoar funding rate papers", "BitMEX research notes"],
            "correlation_to_existing_book_estimate": 0.1,
        },
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }

    accepted, sig_id_good, failures_good = submit_signal(good_signal)
    print(f"\n=== Case 2: well-specified signal ===")
    print(f"Signal ID: {sig_id_good}")
    print(f"Accepted for QSD review: {accepted}")
    print(f"Failures: {len(failures_good)}")
    for f in failures_good:
        print(f"  [{f.category}] {f.message}")

    assert accepted, f"Good signal should have passed mechanical validation. Got: {[(f.category, f.message) for f in failures_good]}"

    # ---- Verify ledger state
    print(f"\n=== Ledger state ===")
    with ledger() as conn:
        for row in conn.execute("SELECT signal_id, status, researcher_id FROM signals"):
            print(f"  signal {row['signal_id']}: status={row['status']} by {row['researcher_id']}")
        print(f"\n  transitions:")
        for row in conn.execute("SELECT entity_id, from_status, to_status, actor, reasoning FROM transitions ORDER BY transition_id"):
            print(f"    {row['entity_id']}: {row['from_status']} -> {row['to_status']} by {row['actor']} ({row['reasoning']})")
        print(f"\n  rejections:")
        for row in conn.execute("SELECT target_id, category, reasoning FROM rejections"):
            print(f"    {row['target_id']}: [{row['category']}] {row['reasoning'][:80]}...")

    pending = pending_qsd_review()
    print(f"\n  pending QSD review: {len(pending)}")
    for p in pending:
        print(f"    {p['signal_id']}")

    print("\nSmoke test passed.")


if __name__ == "__main__":
    # Resolve the target ledger BEFORE any repointing so the guard in
    # _reset_for_test compares against the true production default.
    _smoke_ledger = _resolve_smoke_ledger()
    print(f"smoke_test ledger: {_smoke_ledger}")
    _reset_for_test(_smoke_ledger)
    main(_smoke_ledger)
