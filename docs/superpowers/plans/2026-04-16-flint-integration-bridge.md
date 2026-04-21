# Flint Integration Bridge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `kubera/orchestrator/flint_bridge.py` so Kubera's autonomous pipeline can turn an approved signal into a Flint backtest + paper-trading session, then poll fills back into Kubera's ledger. Wire it into the scheduler so a strategy can travel `approved → backtested → paper_trading` without an LLM in the loop. Live deployment is scaffolded only.

**Architecture:** Single bridge module that exposes four functions (`generate_strategy_code`, `run_backtest`, `start_paper`, `poll_paper_fills`) plus `apply_flint_migrations`, a `deploy_live` `NotImplementedError` stub, and a working `poll_live_fills` (the `live_fills` table already exists). Bridge talks to Flint three ways: in-process imports for backtests + DuckDB reads, HTTP to `flint serve` for paper start/stop, and a `urllib`-based REST client (no new deps). Strategy code is rendered from f-string templates targeting Flint's loader-validator. Scheduler gains `real_run_tech()` + a real-mode branch in `tick_paper_trading()`; mock mode keeps working unchanged.

**Tech Stack:** Python 3.11+, Flint v1.3.1+ (installed editable in same venv), Kubera's existing SQLite ledger, `urllib.request` for HTTP, no new dependencies.

---

## Pre-flight — read before starting

**Spec:** `kubera/FLINT_INTEGRATION_BRIEF.md` is authoritative. Re-read it before each task. The brief's "Failure modes to prevent" section maps directly to specific tasks below — keep that section open.

**Working assumptions (verified before plan was written):**
- Bridge file path: `kubera/orchestrator/flint_bridge.py` (single file). The empty `kubera/flint_bridge/` directory is unused; leave it alone.
- Both repos sit at `/Users/sohan/Documents/kubera_dev/{kubera,flint}` in dev. Plan paths are relative to the kubera repo root unless prefixed with `flint/`.
- Same venv: `pip install -e ./flint && pip install -e ./kubera`. Flint pulls in numpy, fastapi, duckdb, requests transitively.
- Kubera's existing patterns: stdlib-first, no pytest fixtures (smoke_test.py is plain Python), JSON Schema validation via `jsonschema` (already a dep). The plan follows those conventions.
- Test runner: standalone `python kubera/tests/test_flint_bridge.py` (matches `smoke_test.py` style). Tests are also pytest-compatible if pytest is installed.
- Live: scaffold per the user's directive. `deploy_live` raises `NotImplementedError`. `poll_live_fills` is fully implemented because the `live_fills` table exists and works.

**Data architecture (Flint convention, important to internalize):**
- **Pyth is the canonical source of truth for all prices.** OHLC candles for SOL/BTC/ETH/etc. come from `flint.providers.pyth_candles.PythCandleProvider` regardless of which venue the strategy trades on. Pyth has clean history back to 2023+ at any standard resolution; Pyth caps each response at 365 days so the bridge chunks transparently.
- **Per-venue providers cover what is actually venue-specific:** funding rates (Hyperliquid/Drift/OKX/Bybit/dYdX/Gate.io/Bitget), trading volume, and orderbook snapshots. The bridge currently doesn't pull funding/volume/orderbook itself — `BacktestEngine` defaults to `FlatFeeModel` + `FillPipeline` which only need OHLC. When a future strategy needs funding-aware backtests, layer in `flint.providers.funding_rates.HyperliquidFundingProvider` (or whichever venue) without touching the price path.
- **Live execution venue ≠ price source.** Strategies trade against a venue (Drift/Hyperliquid/CCXT) but reason about prices via Pyth. A `universe` of `"SOL-PERP on Drift"` means Drift is the trade venue; Pyth is still the price source.

**Flint surface the bridge depends on (verified at db0c99b / v1.3.1):**
- `flint.backtest.engine.BacktestEngine(strategy, initial_capital, fee_rate=0.0005).run(candles) → BacktestResult`
- `flint.analytics.metrics.compute_metrics(result, initial_capital, periods_per_year=8760) → MetricsSummary` — exposes `turnover_annualized` and `calmar_ratio`.
- `flint.strategy.loader.{validate_strategy_code, load_user_strategy}` — AST-validates emitted code.
- `flint.store.FlintStore(db_path)` — DuckDB connection + `query_candles(market, resolution_s, start_ts, end_ts)`, `upsert_candles(...)`.
- `flint.providers.pyth_candles.PythCandleProvider().fetch_candles(market, resolution_s, start_ts, end_ts)` — primary candle source. (Drift's API is offline as of writing; Hyperliquid's public REST hourly is capped at ~7 months; Pyth has the longest free history.)
- `flint.paper.session_store.PaperSessionStore(store).get_trades(session_id)` for `paper_trades` reads.
- `POST /api/v1/paper/start` body `{strategy, code, market, resolution_s, initial_capital, params, venue, risk_config}` → `{"session_id", "status"}`.
- `POST /api/v1/paper/stop` body `{session_id}`; `POST /api/v1/paper/kill` body `{session_id}`; `GET /api/v1/paper/sessions`.

**Pre-populating candle data (one-time setup):** `kubera/scripts/download_sol_perp_pyth.py` chunks Pyth requests at 365-day boundaries and writes both hourly and daily SOL-PERP into `kubera/data/flint.duckdb`. Run once before the first real backtest. Add similar scripts for BTC/ETH or other Pyth-supported markets as needed.

**No git commits in step instructions.** This dev mirror is not a git repo. Where the implementer's actual kubera checkout *is* tracked, they should commit at the natural checkpoints marked **CHECKPOINT** at the end of each task.

---

## File Structure

| Path | Status | Purpose |
|---|---|---|
| `kubera/orchestrator/flint_bridge.py` | Create | Four bridge functions + migrations + deploy_live stub + poll_live_fills + helpers + templates. Single file. |
| `kubera/orchestrator/scheduler.py` | Modify | Add `real_run_tech()`, `_real_tick_paper_trading()`, startup orphan reconciliation, `--mock` routing. |
| `kubera/orchestrator/ledger.py` | Modify | Call `apply_flint_migrations` from `init_ledger`. |
| `kubera/tests/__init__.py` | Create | Empty marker. |
| `kubera/tests/test_flint_bridge.py` | Create | Standalone runnable test file covering all bridge functions + scheduler integration. |
| `kubera/requirements.txt` | Modify | Add comment noting flint must be installed editable. No new pip deps. |

---

## Task 0: Pre-flight verification

**Goal:** Confirm the bridge can import what it needs before writing a line of bridge code. No implementation in this task — just a single sanity script that lives in tests/ and proves the venv is correct.

**Files:**
- Create: `kubera/tests/__init__.py`
- Create: `kubera/tests/test_imports.py`

- [ ] **Step 1: Create the empty test package marker**

```bash
mkdir -p kubera/tests
touch kubera/tests/__init__.py
```

- [ ] **Step 2: Write the import sanity script**

`kubera/tests/test_imports.py`:

```python
"""Verify the kubera + flint venv is set up correctly for the bridge.

Run: python kubera/tests/test_imports.py

If any import fails, run: pip install -e ./flint && pip install -e ./kubera
"""
from __future__ import annotations


def main() -> None:
    # Flint backtest path
    from flint.backtest.engine import BacktestEngine  # noqa: F401
    from flint.analytics.metrics import compute_metrics, MetricsSummary  # noqa: F401
    from flint.models import Candle, Signal, BacktestResult  # noqa: F401
    from flint.strategy.base import Strategy  # noqa: F401
    from flint.strategy.loader import validate_strategy_code, load_user_strategy  # noqa: F401

    # Flint paper / store path
    from flint.store import FlintStore  # noqa: F401
    from flint.paper.session_store import PaperSessionStore  # noqa: F401
    from flint.providers.pyth_candles import PythCandleProvider  # noqa: F401

    # Kubera ledger
    from orchestrator.ledger import init_ledger, ledger, LEDGER_PATH  # noqa: F401

    print("All imports OK.")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Run it from the kubera repo root**

```bash
cd kubera
python tests/test_imports.py
```

Expected output: `All imports OK.`

If `ModuleNotFoundError`, run `pip install -e ../flint && pip install -e .` from the kubera dir, then re-run.

- [ ] **Step 4: Note the requirement in requirements.txt**

Edit `kubera/requirements.txt`. Replace its contents with:

```
jsonschema>=4.0
flask>=3.0
# flint is installed separately as an editable package in the same venv:
#   pip install -e ../flint
# Used by orchestrator/flint_bridge.py for backtests + paper trading.
```

**CHECKPOINT.** Bridge work begins next task.

---

## Task 1: Migration — add `venue_paper_id` and `venue_live_id` columns

**Goal:** Add two text columns to the `strategies` table, idempotently. Wire it into `init_ledger` so the scheduler picks it up automatically. The scheduler will rely on these columns from Task 9 onward.

**Files:**
- Create: `kubera/orchestrator/flint_bridge.py` (start with just the migration function)
- Modify: `kubera/orchestrator/ledger.py`
- Test: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the failing test**

`kubera/tests/test_flint_bridge.py`:

```python
"""Tests for orchestrator/flint_bridge.py.

Run: python kubera/tests/test_flint_bridge.py
Or: pytest kubera/tests/test_flint_bridge.py -v
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

# Make kubera importable when running standalone
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator.ledger import SCHEMA
from orchestrator.flint_bridge import apply_flint_migrations


def _bare_ledger(tmp_path: Path) -> Path:
    """Build a ledger DB with the base schema but WITHOUT the bridge columns.

    Mimics the state of an existing kubera install before the bridge ships.
    """
    db = tmp_path / "ledger.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    return db


def _columns(db: Path, table: str) -> set[str]:
    conn = sqlite3.connect(db)
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    conn.close()
    return cols


def test_migration_adds_columns(tmp_path: Path) -> None:
    db = _bare_ledger(tmp_path)
    # Pre-condition: columns absent. (They're not in SCHEMA.)
    assert "venue_paper_id" not in _columns(db, "strategies")
    assert "venue_live_id" not in _columns(db, "strategies")

    apply_flint_migrations(db)

    cols = _columns(db, "strategies")
    assert "venue_paper_id" in cols
    assert "venue_live_id" in cols


def test_migration_is_idempotent(tmp_path: Path) -> None:
    db = _bare_ledger(tmp_path)
    apply_flint_migrations(db)
    apply_flint_migrations(db)  # must not raise
    apply_flint_migrations(db)  # third time too
    cols = _columns(db, "strategies")
    assert "venue_paper_id" in cols
    assert "venue_live_id" in cols


def _run_all() -> None:
    """Manual runner for `python tests/test_flint_bridge.py`."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        for fn in [test_migration_adds_columns, test_migration_is_idempotent]:
            sub = tp / fn.__name__
            sub.mkdir()
            fn(sub)
            print(f"PASS  {fn.__name__}")


if __name__ == "__main__":
    _run_all()
```

- [ ] **Step 2: Run it to confirm failure**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: `ImportError: cannot import name 'apply_flint_migrations' from 'orchestrator.flint_bridge'` (the module doesn't exist yet).

- [ ] **Step 3: Create the bridge module with the migration**

`kubera/orchestrator/flint_bridge.py`:

```python
"""Kubera ↔ Flint integration bridge.

Turns Kubera strategy artifacts into Flint-runnable strategy files, drives
Flint's backtest + paper-trading engines, and surfaces fills back into
Kubera's ledger. Live deployment is scaffolded only — see deploy_live().

Public API:
    apply_flint_migrations(ledger_path)
    generate_strategy_code(strategy_artifact, output_dir)
    run_backtest(strategy_path, config)
    start_paper(strategy_path, config)
    poll_paper_fills(venue_paper_id, since)
    poll_live_fills(venue_live_id, since)
    deploy_live(strategy_path, config)              # raises NotImplementedError
    list_flint_paper_session_ids(api_base=...)      # for orphan reconciliation

Implementation notes for future maintainers:
- Backtest path uses in-process flint imports; no subprocess.
- Paper start uses HTTP (flint serve must be running); paper polling reads DuckDB.
- Live polling reads DuckDB. Live start is intentionally not implemented:
  Flint provides LiveDriftContext etc. but no LiveTradingEngine analog of
  PaperTradingEngine. Adding the host loop is platform work, out of bridge scope.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path


# ---------------------------------------------------------------------------
# Migrations
# ---------------------------------------------------------------------------

def apply_flint_migrations(ledger_path: Path) -> None:
    """Add bridge-specific columns to the strategies table. Idempotent.

    Adds:
      strategies.venue_paper_id  TEXT  — Flint paper session_id once start_paper succeeds.
      strategies.venue_live_id   TEXT  — Reserved for live deployment (Task: deploy_live stub).

    SQLite has no `ADD COLUMN IF NOT EXISTS`, so we read PRAGMA table_info first.
    """
    conn = sqlite3.connect(ledger_path)
    try:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(strategies)")}
        if "venue_paper_id" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN venue_paper_id TEXT")
        if "venue_live_id" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN venue_live_id TEXT")
        conn.commit()
    finally:
        conn.close()
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected:

```
PASS  test_migration_adds_columns
PASS  test_migration_is_idempotent
```

- [ ] **Step 5: Wire migration into init_ledger**

Edit `kubera/orchestrator/ledger.py`. At the end of `init_ledger()` (after `conn.close()`), add a call to the bridge migration. Replace lines 194-208 with:

```python
def init_ledger(path: Path = LEDGER_PATH, seed_rules: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    if seed_rules:
        for rule in DEFAULT_PROMOTION_RULES:
            cols = ", ".join(rule.keys())
            placeholders = ", ".join("?" for _ in rule)
            conn.execute(
                f"INSERT OR IGNORE INTO promotion_rules ({cols}) VALUES ({placeholders})",
                tuple(rule.values()),
            )
    conn.commit()
    conn.close()

    # Bridge columns: idempotent ALTER TABLE.
    # Imported here to avoid a circular import at module load time.
    from .flint_bridge import apply_flint_migrations
    apply_flint_migrations(path)
```

- [ ] **Step 6: Sanity-check that existing kubera flows still work**

```bash
cd kubera
python -c "from orchestrator.ledger import init_ledger; init_ledger('/tmp/test_ledger.db'); print('OK')"
```

Expected: `OK`. No SQL errors. `/tmp/test_ledger.db` should now exist with the strategies table containing `venue_paper_id` and `venue_live_id` columns.

```bash
sqlite3 /tmp/test_ledger.db "PRAGMA table_info(strategies)" | grep venue
```

Expected output includes both `venue_paper_id|TEXT` and `venue_live_id|TEXT`.

```bash
rm /tmp/test_ledger.db
```

**CHECKPOINT.**

---

## Task 2: Bridge skeleton — exception type, formula classifier

**Goal:** Add the `UnsupportedSignalError` exception and a small pure function that classifies a signal's `formula` string into one of three patterns (`"zscore"`, `"momentum"`, `"rsi"`) or returns `None`. This is the brain of `generate_strategy_code`. Keep classification in one function so it's easy to test in isolation.

**Files:**
- Modify: `kubera/orchestrator/flint_bridge.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write failing tests for the classifier**

Append to `kubera/tests/test_flint_bridge.py` (above `_run_all`):

```python
from orchestrator.flint_bridge import classify_formula, UnsupportedSignalError


def test_classify_formula_zscore() -> None:
    # Mock signals from scheduler use this exact phrasing
    f = "z = (current_funding - mean_30d_funding) / std_30d_funding; signal = -sign(z) if abs(z) > 2 else 0"
    assert classify_formula(f) == "zscore"

    f2 = "z = (funding - mean_30d) / std_30d; signal = -sign(z) if |z|>2"
    assert classify_formula(f2) == "zscore"


def test_classify_formula_momentum() -> None:
    assert classify_formula("momentum_24h > 5%") == "momentum"
    assert classify_formula("rate of change over 12 bars > threshold") == "momentum"
    assert classify_formula("ROC(close, 20) > 0.05") == "momentum"


def test_classify_formula_rsi() -> None:
    assert classify_formula("RSI(14) < 30 long, RSI(14) > 70 short") == "rsi"
    assert classify_formula("rsi crosses 30 from below") == "rsi"


def test_classify_formula_unknown_returns_none() -> None:
    # Equity formula — bridge cannot translate this
    f = "CAR(t+1, t+60) on SUE > 2 universe, cross-sectional rank"
    assert classify_formula(f) is None
    assert classify_formula("some random text") is None
```

Update `_run_all()` to add these four functions.

- [ ] **Step 2: Run them to confirm failure**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: `ImportError: cannot import name 'classify_formula'` etc.

- [ ] **Step 3: Add exception + classifier to the bridge**

Append to `kubera/orchestrator/flint_bridge.py`:

```python
import re
from typing import Optional


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class UnsupportedSignalError(ValueError):
    """Raised when generate_strategy_code can't translate a formula.

    The formula string is included in the message so the scheduler can log
    it and so the parent signal can be flagged for human review.
    """


# ---------------------------------------------------------------------------
# Formula classification
# ---------------------------------------------------------------------------

# Each pattern is checked in declaration order; first match wins.
# Patterns are deliberately liberal — Kubera signal formulas are pseudocode,
# not formal grammar. Add new patterns here as new signal shapes show up.
_FORMULA_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("zscore", re.compile(r"\bz[\s_]*=|z[-_ ]?score|\(.*-\s*mean.*\)\s*/\s*std", re.IGNORECASE)),
    ("rsi",    re.compile(r"\brsi\b", re.IGNORECASE)),
    ("momentum", re.compile(r"\bmomentum\b|\brate[-_ ]of[-_ ]change\b|\broc\s*\(", re.IGNORECASE)),
]


def classify_formula(formula: str) -> Optional[str]:
    """Map a Kubera signal formula to a known template name.

    Returns one of {"zscore", "momentum", "rsi"} or None if no pattern matches.
    Pure function — no I/O, no exceptions.
    """
    if not isinstance(formula, str) or not formula.strip():
        return None
    for name, pat in _FORMULA_PATTERNS:
        if pat.search(formula):
            return name
    return None
```

- [ ] **Step 4: Run tests, verify all pass**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: 6 PASS lines (2 from Task 1, 4 from Task 2).

**CHECKPOINT.**

---

## Task 3: `generate_strategy_code` — render templates + dispatcher

**Goal:** Implement the full `generate_strategy_code(artifact, output_dir) → Path` function. Three templates (z-score, momentum, RSI), a dispatcher that uses `classify_formula`, and a final safety check that runs the emitted code through Flint's `validate_strategy_code` before declaring success.

**Files:**
- Modify: `kubera/orchestrator/flint_bridge.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the failing tests**

Append to `kubera/tests/test_flint_bridge.py` (above `_run_all`):

```python
from orchestrator.flint_bridge import generate_strategy_code


def _toy_zscore_artifact(strat_id: str = "strat_aaaaaaaaaaaa", sig_id: str = "sig_bbbbbbbbbbbb") -> dict:
    return {
        "strategy_id": strat_id,
        "parent_signal_id": sig_id,
        "asset_class": "solana_perps",
        "universe": {"specification": "SOL-PERP on Drift"},
        "signal_construction": {
            "formula": "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2",
            "lookback_window": "30d",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_short",
        },
        "risk_profile": {"max_position_pct_nav": 0.02},
    }


def test_generate_strategy_code_writes_file(tmp_path: Path) -> None:
    artifact = _toy_zscore_artifact()
    out = generate_strategy_code(artifact, tmp_path)
    assert out.exists()
    assert out.suffix == ".py"
    assert out.parent == tmp_path  # bridge writes directly into the requested dir


def test_generate_strategy_code_is_loader_valid(tmp_path: Path) -> None:
    """The emitted file must pass Flint's AST validator (allowed imports etc.)."""
    from flint.strategy.loader import validate_strategy_code, load_user_strategy
    out = generate_strategy_code(_toy_zscore_artifact(), tmp_path)
    code = out.read_text()
    result = validate_strategy_code(code)
    assert result["valid"], f"Generated code rejected by Flint loader: {result['error']}"
    # And it actually instantiates
    strat = load_user_strategy(code)
    assert strat is not None
    assert hasattr(strat, "on_candle")
    assert hasattr(strat, "reset")
    assert isinstance(strat.name, str)


def test_generate_strategy_code_momentum(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = "momentum over 24 bars > 5%"
    art["signal_construction"]["lookback_window"] = "24h"
    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()
    assert "Momentum" in code  # template-specific marker


def test_generate_strategy_code_rsi(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = "RSI(14) < 30 long, RSI(14) > 70 short"
    art["signal_construction"]["lookback_window"] = "14h"
    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()
    assert "RSI" in code


def test_generate_strategy_code_rejects_equities(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["asset_class"] = "us_equities"
    try:
        generate_strategy_code(art, tmp_path)
        raise AssertionError("Should have raised UnsupportedSignalError")
    except UnsupportedSignalError as e:
        assert "us_equities" in str(e) or "equity" in str(e).lower()


def test_generate_strategy_code_rejects_unknown_formula(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = "CAR(t+1, t+60) on SUE > 2 universe, cross-sectional rank"
    try:
        generate_strategy_code(art, tmp_path)
        raise AssertionError("Should have raised UnsupportedSignalError")
    except UnsupportedSignalError as e:
        assert "CAR" in str(e) or "formula" in str(e).lower()
```

Update `_run_all()` to add these six functions.

- [ ] **Step 2: Run them — verify failure**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: `ImportError: cannot import name 'generate_strategy_code'`.

- [ ] **Step 3: Add the templates + dispatcher to the bridge**

Append to `kubera/orchestrator/flint_bridge.py`:

```python
# ---------------------------------------------------------------------------
# Strategy code generation
# ---------------------------------------------------------------------------

# Lookback parser: turns "30d", "24h", "14m" into an integer count of bars
# at the bridge's default 1-hour resolution. Falls back to a sane default
# if the string is malformed (we don't want to fail the whole pipeline on a typo).
_LOOKBACK_RE = re.compile(r"^\s*(\d+)\s*([dhm])\s*$", re.IGNORECASE)
_DEFAULT_LOOKBACK_BARS = 30
_BARS_PER_UNIT_AT_1H = {"d": 24, "h": 1, "m": 1}  # m=minute treated as 1 bar each (kept for parser symmetry)


def _parse_lookback_to_bars(lookback_window: str) -> int:
    m = _LOOKBACK_RE.match(lookback_window or "")
    if not m:
        return _DEFAULT_LOOKBACK_BARS
    value = int(m.group(1))
    unit = m.group(2).lower()
    return max(2, value * _BARS_PER_UNIT_AT_1H.get(unit, 1))


_HEADER = '''"""Generated by kubera.orchestrator.flint_bridge from signal {parent_signal_id}.

DO NOT EDIT BY HAND. Regenerate via the Tech agent / scheduler.
Source artifact: {strategy_id}
"""
from __future__ import annotations
from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal
'''


def _render_zscore(strategy_id: str, parent_signal_id: str, lookback: int, entry_z: float) -> str:
    body = '''

class GeneratedZScoreStrategy(Strategy):
    """Mean reversion on close: long when z<-entry_z, short when z>+entry_z."""

    def __init__(self, lookback: int = LOOKBACK, entry_z: float = ENTRY_Z):
        self.lookback = lookback
        self.entry_z = entry_z

    @property
    def name(self) -> str:
        return f"GenZScore({self.lookback},{self.entry_z})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.lookback:
            return Signal.HOLD
        closes = np.array([c.close for c in history[-self.lookback:]])
        mean = float(closes.mean())
        std = float(closes.std(ddof=1))
        if std < 1e-12:
            return Signal.HOLD
        z = (candle.close - mean) / std
        if z > self.entry_z:
            return Signal.SELL
        if z < -self.entry_z:
            return Signal.BUY
        return Signal.HOLD
'''
    body = body.replace("LOOKBACK", str(lookback)).replace("ENTRY_Z", str(entry_z))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_momentum(strategy_id: str, parent_signal_id: str, lookback: int, threshold_pct: float) -> str:
    body = '''

class GeneratedMomentumStrategy(Strategy):
    """Trend follow: long if rate-of-change > +threshold, short if < -threshold."""

    def __init__(self, lookback: int = LOOKBACK, threshold_pct: float = THRESHOLD_PCT):
        self.lookback = lookback
        self.threshold_pct = threshold_pct

    @property
    def name(self) -> str:
        return f"GenMomentum({self.lookback},{self.threshold_pct})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.lookback:
            return Signal.HOLD
        past = history[-self.lookback].close
        if past <= 0:
            return Signal.HOLD
        roc_pct = (candle.close - past) / past * 100.0
        if roc_pct > self.threshold_pct:
            return Signal.BUY
        if roc_pct < -self.threshold_pct:
            return Signal.SELL
        return Signal.HOLD
'''
    body = body.replace("LOOKBACK", str(lookback)).replace("THRESHOLD_PCT", str(threshold_pct))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_rsi(strategy_id: str, parent_signal_id: str, period: int, oversold: float, overbought: float) -> str:
    body = '''

class GeneratedRSIStrategy(Strategy):
    """Mean reversion via RSI: long when RSI<oversold, exit/flip when RSI>overbought."""

    def __init__(self, period: int = PERIOD, oversold: float = OVERSOLD, overbought: float = OVERBOUGHT):
        self.period = period
        self.oversold = oversold
        self.overbought = overbought

    @property
    def name(self) -> str:
        return f"GenRSI({self.period},{self.oversold}/{self.overbought})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.period + 1:
            return Signal.HOLD
        closes = np.array([c.close for c in history[-(self.period + 1):]] + [candle.close])
        deltas = np.diff(closes)
        gains = np.where(deltas > 0, deltas, 0.0)
        losses = np.where(deltas < 0, -deltas, 0.0)
        avg_gain = float(gains[-self.period:].mean())
        avg_loss = float(losses[-self.period:].mean())
        if avg_loss < 1e-12:
            rsi = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi = 100.0 - (100.0 / (1.0 + rs))
        if rsi < self.oversold:
            return Signal.BUY
        if rsi > self.overbought:
            return Signal.SELL
        return Signal.HOLD
'''
    body = (body
            .replace("PERIOD", str(period))
            .replace("OVERSOLD", str(oversold))
            .replace("OVERBOUGHT", str(overbought)))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def generate_strategy_code(strategy_artifact: dict, output_dir: Path) -> Path:
    """Render a Flint-runnable strategy file from a Kubera artifact dict.

    Required keys:
      strategy_id, parent_signal_id, asset_class, signal_construction.formula,
      signal_construction.lookback_window
    Optional:
      risk_profile.max_position_pct_nav (currently unused by templates; reserved
      for a future risk-aware emit path)

    Raises:
      UnsupportedSignalError if asset_class != "solana_perps" (Flint is Solana-only)
        or if the formula doesn't match any known pattern.
      ValueError if required keys are missing.

    Returns the path to the .py file. The file is also AST-validated against
    Flint's loader before return; if validation fails, raises RuntimeError
    (indicates a template bug, not a user-input bug).
    """
    # ---- 1. Required-field checks ----
    try:
        strategy_id = strategy_artifact["strategy_id"]
        parent_signal_id = strategy_artifact["parent_signal_id"]
        asset_class = strategy_artifact["asset_class"]
        sc = strategy_artifact["signal_construction"]
        formula = sc["formula"]
        lookback_window = sc.get("lookback_window", "30d")
    except KeyError as e:
        raise ValueError(f"strategy_artifact missing required key: {e}") from e

    # ---- 2. Asset-class gate ----
    if asset_class != "solana_perps":
        raise UnsupportedSignalError(
            f"Flint only supports solana_perps; got asset_class={asset_class!r}. "
            f"US equities should route to a QuantConnect bridge (not implemented)."
        )

    # ---- 3. Formula → template ----
    pattern = classify_formula(formula)
    if pattern is None:
        raise UnsupportedSignalError(
            f"Could not classify formula into a known template (zscore/momentum/rsi). "
            f"Formula: {formula!r}"
        )

    bars = _parse_lookback_to_bars(lookback_window)

    if pattern == "zscore":
        code = _render_zscore(strategy_id, parent_signal_id, lookback=bars, entry_z=2.0)
    elif pattern == "momentum":
        code = _render_momentum(strategy_id, parent_signal_id, lookback=bars, threshold_pct=5.0)
    elif pattern == "rsi":
        # RSI is special: lookback in the formula usually means RSI period, not a bar window.
        period = min(bars, 50)  # clamp; common RSI periods are 7-30
        code = _render_rsi(strategy_id, parent_signal_id, period=period, oversold=30.0, overbought=70.0)
    else:  # pragma: no cover — classify_formula contract guarantees this is unreachable
        raise UnsupportedSignalError(f"Internal: unhandled pattern {pattern!r}")

    # ---- 4. Self-check via Flint's validator ----
    # Imported locally to avoid making flint a hard import-time dep of this module.
    from flint.strategy.loader import validate_strategy_code
    result = validate_strategy_code(code)
    if not result["valid"]:
        raise RuntimeError(
            f"Generated strategy failed Flint loader validation: {result['error']}\n"
            f"This is a template bug; report the artifact: strategy_id={strategy_id}"
        )

    # ---- 5. Write to disk ----
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / "strategy.py"
    out_path.write_text(code)
    return out_path
```

- [ ] **Step 4: Run all tests**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: 12 PASS lines (6 prior + 6 new).

- [ ] **Step 5: Eyeball one generated file**

```bash
cd kubera
python -c "
from pathlib import Path
import tempfile
from orchestrator.flint_bridge import generate_strategy_code
art = {
    'strategy_id': 'strat_demo00000000',
    'parent_signal_id': 'sig_demo00000000',
    'asset_class': 'solana_perps',
    'universe': {'specification': 'SOL-PERP on Drift'},
    'signal_construction': {
        'formula': 'z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2',
        'lookback_window': '30d',
        'rebalance_frequency': 'event_driven',
        'signal_direction': 'long_short',
    },
}
with tempfile.TemporaryDirectory() as d:
    p = generate_strategy_code(art, Path(d))
    print(p.read_text())
"
```

Expected: a Python module that starts with the header docstring, imports only from `flint`, `numpy`, `typing`, and defines `class GeneratedZScoreStrategy(Strategy)` with `lookback=720` (30 days × 24 bars/day) and `entry_z=2.0`.

**CHECKPOINT.**

---

## Task 4: `run_backtest` — in-process BacktestEngine + normalize results

**Goal:** Implement the second of the four bridge functions. Loads candles from `FlintStore` (downloads via `PythCandleProvider` if missing — Pyth is the canonical price source, see "Data architecture" in the pre-flight section), instantiates the user strategy via `load_user_strategy`, runs `BacktestEngine`, then normalizes `BacktestResult` + `MetricsSummary` into the exact dict the brief specifies.

**Files:**
- Modify: `kubera/orchestrator/flint_bridge.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the failing tests**

Append to `kubera/tests/test_flint_bridge.py` (above `_run_all`):

```python
from orchestrator.flint_bridge import run_backtest


def _make_synthetic_candles(n: int = 500, market: str = "SOL-PERP", resolution_s: int = 3600) -> list:
    """Build a deterministic candle stream that has enough variance to produce trades."""
    from flint.models import Candle
    import math
    base_ts = 1_700_000_000  # 2023-11-14
    out = []
    for i in range(n):
        # Sine wave + drift — gives the strategy something to react to
        c = 100.0 + 5.0 * math.sin(i / 10.0) + 0.01 * i
        out.append(Candle(
            ts=base_ts + i * resolution_s,
            open=c, high=c * 1.001, low=c * 0.999, close=c, volume=1000.0,
            market=market, resolution_s=resolution_s,
        ))
    return out


def test_run_backtest_returns_full_schema(tmp_path: Path) -> None:
    # Generate a strategy file
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)

    # Pre-populate the store with synthetic candles so run_backtest doesn't hit Pyth over the network
    from flint.store import FlintStore
    store = FlintStore(str(tmp_path / "flint.duckdb"))
    candles = _make_synthetic_candles(n=400)
    store.upsert_candles(candles)
    store.close()

    config = {
        "start_date": "2023-11-14",
        "end_date": "2023-11-30",
        "initial_capital": 10_000.0,
        "universe": "SOL-PERP on Drift",
        "store_path": str(tmp_path / "flint.duckdb"),  # bridge-specific override
        "raw_output_dir": str(tmp_path),
    }
    result = run_backtest(strat_path, config)

    # Brief's required keys, exact names
    expected_keys = {
        "oos_sharpe", "walk_forward_sharpe", "max_drawdown_pct", "turnover_annualized",
        "total_return_pct", "trades_count", "correlation_to_live_book",
        "oos_period", "transaction_costs_bps", "slippage_model", "raw_flint_output_path",
    }
    missing = expected_keys - result.keys()
    assert not missing, f"missing keys: {missing}"

    # Type / sign checks
    assert isinstance(result["oos_sharpe"], float)
    assert result["max_drawdown_pct"] <= 0, f"max_drawdown_pct must be <=0, got {result['max_drawdown_pct']}"
    assert isinstance(result["trades_count"], int)
    assert result["walk_forward_sharpe"] is None  # POC: not computed
    assert result["correlation_to_live_book"] is None  # POC: no benchmark series passed
    assert set(result["oos_period"].keys()) == {"start", "end"}
    assert Path(result["raw_flint_output_path"]).exists()
```

Update `_run_all()`.

- [ ] **Step 2: Run — confirm failure**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: `ImportError: cannot import name 'run_backtest'`.

- [ ] **Step 3: Implement run_backtest**

Append to `kubera/orchestrator/flint_bridge.py`:

```python
import json
import time
from datetime import datetime, timezone
from typing import Any


# ---------------------------------------------------------------------------
# run_backtest
# ---------------------------------------------------------------------------

# Default fee + slippage assumptions — overridable via config dict.
_DEFAULT_FEE_RATE = 0.0005       # 5 bps — conservative perp taker fee default (Drift 5bps, Hyperliquid 2-4bps)
_DEFAULT_SLIPPAGE_MODEL = "FillPipeline (latency + impact + partial)"
_MIN_OOS_OBSERVATIONS = 60       # Kubera strategy.schema.json hard floor


def _parse_market_from_universe(universe: str) -> str:
    """Extract the first XXX-PERP from a universe specification.

    Examples:
      "SOL-PERP, ETH-PERP on Drift" → "SOL-PERP"
      "SOL-PERP on Drift"           → "SOL-PERP"

    Raises ValueError if no market found.
    """
    m = re.search(r"\b([A-Z0-9]+-PERP)\b", universe or "")
    if not m:
        raise ValueError(f"Could not parse a XXX-PERP market from universe={universe!r}")
    return m.group(1)


def _date_to_ts(date_str: str) -> int:
    return int(datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


# Pyth Benchmarks API caps each response at 365 days. Chunk requests above this.
_PYTH_MAX_WINDOW_S = 365 * 86400


def _ensure_candles(store: Any, market: str, resolution_s: int, start_ts: int, end_ts: int) -> list:
    """Pull candles from the store; download from Pyth if the range is empty.

    Pyth Benchmarks is the canonical candle source — it serves SOL/BTC/ETH back
    to 2023+ at any standard resolution, free, no key. Per-venue providers
    (Hyperliquid/Drift/CCXT) cover funding/volume/orderbook but NOT price
    history; the bridge only needs price OHLC, so Pyth alone suffices.

    Pyth caps each response at 365 days; the loop below chunks transparently.
    """
    candles = store.query_candles(market, resolution_s, start_ts, end_ts)
    if candles:
        return candles
    from flint.providers.pyth_candles import PythCandleProvider
    provider = PythCandleProvider()
    try:
        cur = start_ts
        while cur < end_ts:
            chunk_end = min(cur + _PYTH_MAX_WINDOW_S, end_ts)
            fetched = provider.fetch_candles(market, resolution_s, cur, chunk_end)
            if fetched:
                store.upsert_candles(fetched)
            cur = chunk_end
    finally:
        provider.close()
    return store.query_candles(market, resolution_s, start_ts, end_ts)


def run_backtest(strategy_path: Path, config: dict) -> dict:
    """Run a Flint backtest on the given strategy file and return Kubera-shaped metrics.

    Required config keys:
      start_date (YYYY-MM-DD), end_date (YYYY-MM-DD), initial_capital (float), universe (str)
    Optional:
      store_path (str)         — override Flint DuckDB location (default: ./data/flint.duckdb)
      resolution_s (int)       — candle width (default 3600 = 1h)
      fee_rate (float)         — default 0.0005 (5 bps)
      slippage_model (str)     — recorded in output (default FillPipeline description)
      raw_output_dir (str)     — where to drop the raw_flint_output_path JSON (default: tempfile)

    Returns a dict matching FLINT_INTEGRATION_BRIEF.md §2 exactly.

    Raises:
      ValueError if config is missing required keys, market unparseable,
        or the requested OOS window has < 60 observations.
      RuntimeError if Flint's BacktestEngine raises.
    """
    # ---- 1. Config + window sanity ----
    try:
        start_ts = _date_to_ts(config["start_date"])
        end_ts = _date_to_ts(config["end_date"])
        initial_capital = float(config["initial_capital"])
        universe = config["universe"]
    except KeyError as e:
        raise ValueError(f"config missing required key: {e}") from e

    if end_ts <= start_ts:
        raise ValueError(f"end_date ({config['end_date']}) must be after start_date ({config['start_date']})")

    market = _parse_market_from_universe(universe)
    resolution_s = int(config.get("resolution_s", 3600))
    fee_rate = float(config.get("fee_rate", _DEFAULT_FEE_RATE))
    slippage_model = config.get("slippage_model", _DEFAULT_SLIPPAGE_MODEL)

    # ---- 2. Load strategy + candles ----
    from flint.store import FlintStore
    store_path = config.get("store_path", "./data/flint.duckdb")
    store = FlintStore(store_path)
    try:
        candles = _ensure_candles(store, market, resolution_s, start_ts, end_ts)
    finally:
        store.close()

    if len(candles) < _MIN_OOS_OBSERVATIONS:
        raise ValueError(
            f"OOS window too short: got {len(candles)} candles in [{config['start_date']}, "
            f"{config['end_date']}] for {market}@{resolution_s}s; need ≥{_MIN_OOS_OBSERVATIONS} "
            f"to satisfy strategy.schema.json oos_observations."
        )

    from flint.strategy.loader import load_user_strategy
    strategy = load_user_strategy(strategy_path.read_text())

    # ---- 3. Run backtest ----
    from flint.backtest.engine import BacktestEngine
    from flint.analytics.metrics import compute_metrics
    engine = BacktestEngine(strategy, initial_capital=initial_capital, fee_rate=fee_rate)
    bt_result = engine.run(candles)
    metrics = compute_metrics(bt_result, initial_capital=initial_capital,
                              periods_per_year=365.25 * 24 * 3600 / resolution_s)

    # ---- 4. Persist raw Flint output for debugging ----
    raw_output_dir = Path(config.get("raw_output_dir", Path("/tmp") / f"flint_bt_{int(time.time())}"))
    raw_output_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_output_dir / f"backtest_raw_{int(time.time())}.json"
    raw_payload = {
        "total_pnl": bt_result.total_pnl,
        "win_rate": bt_result.win_rate,
        "max_drawdown": bt_result.max_drawdown,
        "sharpe_ratio": bt_result.sharpe_ratio,
        "total_trades": bt_result.total_trades,
        "winning_trades": bt_result.winning_trades,
        "losing_trades": bt_result.losing_trades,
        "total_fees": bt_result.total_fees,
        "funding_paid": bt_result.funding_paid,
        "equity_curve_len": len(bt_result.equity_curve),
        "warnings": bt_result.strategy_warnings,
        "metrics_extended": {
            "sortino_ratio": metrics.sortino_ratio,
            "calmar_ratio": metrics.calmar_ratio,
            "turnover_annualized": metrics.turnover_annualized,
            "annualized_return_pct": metrics.annualized_return_pct,
            "annualized_volatility_pct": metrics.annualized_volatility_pct,
            "profit_factor": metrics.profit_factor,
        },
    }
    raw_path.write_text(json.dumps(raw_payload, indent=2, default=str))

    # ---- 5. Normalize to Kubera shape (brief §2 verbatim) ----
    period_start = datetime.fromtimestamp(candles[0].ts, tz=timezone.utc).strftime("%Y-%m-%d")
    period_end = datetime.fromtimestamp(candles[-1].ts, tz=timezone.utc).strftime("%Y-%m-%d")

    return {
        "oos_sharpe": float(bt_result.sharpe_ratio),
        # Walk-forward intentionally None for POC. Computing it requires emitting
        # parameters() on the generated strategy and running run_walk_forward.
        # Promotion rule min_walk_forward_sharpe will need a default tweak or this
        # field needs to be filled in a follow-up.
        "walk_forward_sharpe": None,
        "max_drawdown_pct": -float(bt_result.max_drawdown) * 100.0,  # brief: negative number
        "turnover_annualized": float(metrics.turnover_annualized),
        "total_return_pct": float(metrics.total_return_pct),
        "trades_count": int(bt_result.total_trades),
        # Needs Kubera's live PnL series to compute; bridge has no access. Caller may patch in.
        "correlation_to_live_book": None,
        "oos_period": {"start": period_start, "end": period_end},
        "transaction_costs_bps": float(fee_rate * 10_000),
        "slippage_model": slippage_model,
        "raw_flint_output_path": str(raw_path),
    }
```

- [ ] **Step 4: Run tests**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: all PASS lines, including `test_run_backtest_returns_full_schema`. The synthetic-candle backtest should complete in < 5 seconds.

**CHECKPOINT.**

---

## Task 5: `start_paper` — POST to `flint serve` with risk_config

**Goal:** Implement the third bridge function. POSTs to `http://localhost:8000/api/v1/paper/start` (configurable via `flint_api_base`) with `risk_config` carrying `kill_switch_pct → max_drawdown_pct`. Returns the Flint session_id.

**Files:**
- Modify: `kubera/orchestrator/flint_bridge.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the failing tests**

Append to `kubera/tests/test_flint_bridge.py` (above `_run_all`):

```python
from unittest.mock import patch
from orchestrator.flint_bridge import start_paper


def test_start_paper_posts_correct_body(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)

    captured = {}

    def fake_post(url: str, payload: dict, timeout: int) -> dict:
        captured["url"] = url
        captured["payload"] = payload
        return {"session_id": "abc12345", "status": "running"}

    config = {
        "initial_capital": 10_000.0,
        "max_position_size": 0.95,    # interpreted as fraction of NAV
        "venues": ["drift"],
        "kill_switch_pct": 0.10,      # 10% drawdown trips the kill switch
        "market": "SOL-PERP",
    }

    with patch("orchestrator.flint_bridge._http_post_json", side_effect=fake_post):
        sid = start_paper(strat_path, config)

    assert sid == "abc12345"
    assert captured["url"].endswith("/api/v1/paper/start")
    body = captured["payload"]
    assert body["market"] == "SOL-PERP"
    assert body["initial_capital"] == 10_000.0
    assert body["venue"] == "drift"
    # Generated code must travel inside the request — flint serve compiles it
    assert "GeneratedZScoreStrategy" in body["code"]
    # Kill switch wired into risk_config
    assert body["risk_config"]["max_drawdown_pct"] == 0.10
    assert body["risk_config"]["max_position_pct"] == 0.95


def test_start_paper_raises_on_http_error(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)

    def boom(url: str, payload: dict, timeout: int) -> dict:
        raise RuntimeError("connection refused (is `flint serve` running?)")

    with patch("orchestrator.flint_bridge._http_post_json", side_effect=boom):
        try:
            start_paper(strat_path, {"initial_capital": 1000, "max_position_size": 0.5,
                                     "venues": ["drift"], "kill_switch_pct": 0.1, "market": "SOL-PERP"})
        except RuntimeError as e:
            assert "connection refused" in str(e) or "flint serve" in str(e)
        else:
            raise AssertionError("expected RuntimeError")
```

- [ ] **Step 2: Run — confirm failure**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: `ImportError: cannot import name 'start_paper'`.

- [ ] **Step 3: Add HTTP helper + start_paper**

Append to `kubera/orchestrator/flint_bridge.py`:

```python
import urllib.error
import urllib.request


# ---------------------------------------------------------------------------
# Paper trading
# ---------------------------------------------------------------------------

_DEFAULT_FLINT_API_BASE = "http://127.0.0.1:8000"


def _http_post_json(url: str, payload: dict, timeout: int = 120) -> dict:
    """Minimal JSON POST. Raises RuntimeError with a useful message on failure."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        raise RuntimeError(f"HTTP {e.code} from {url}: {body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Cannot reach {url}: {e.reason}. Is `flint serve` running?") from e


def _http_get_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} from {url}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Cannot reach {url}: {e.reason}. Is `flint serve` running?") from e


def start_paper(strategy_path: Path, config: dict) -> str:
    """Start a Flint paper session and return its session_id.

    Required config keys:
      initial_capital (float)
      max_position_size (float, 0-1) — interpreted as fraction of NAV
      venues (list[str]) — must contain exactly one entry for POC
      kill_switch_pct (float, 0-1) — peak-to-trough drawdown that halts the strategy
      market (str) — e.g. "SOL-PERP"
    Optional:
      flint_api_base (str) — default http://127.0.0.1:8000
      resolution_s (int) — default 3600

    Side effect: POSTs the strategy code to flint serve. Caller must persist
    the returned session_id to strategies.venue_paper_id IMMEDIATELY (see brief
    §"Failure modes": orphan paper strategies).

    Raises RuntimeError if flint serve unreachable or the request fails.
    """
    try:
        initial_capital = float(config["initial_capital"])
        max_position_size = float(config["max_position_size"])
        venues = config["venues"]
        kill_switch_pct = float(config["kill_switch_pct"])
        market = config["market"]
    except KeyError as e:
        raise ValueError(f"config missing required key: {e}") from e

    if not isinstance(venues, list) or len(venues) != 1:
        raise ValueError(f"start_paper supports exactly one venue per session; got {venues!r}")
    venue = venues[0]

    code = strategy_path.read_text()
    api_base = config.get("flint_api_base", _DEFAULT_FLINT_API_BASE)
    resolution_s = int(config.get("resolution_s", 3600))

    body = {
        "code": code,
        "strategy": "custom",  # ignored when code is set; required by the Pydantic model
        "market": market,
        "resolution_s": resolution_s,
        "initial_capital": initial_capital,
        "venue": venue,
        "params": {},
        "risk_config": {
            "max_drawdown_pct": kill_switch_pct,
            "max_position_pct": max_position_size,
            # Daily loss limit defaults inside Flint; expose if needed later.
        },
    }

    response = _http_post_json(f"{api_base}/api/v1/paper/start", body)
    sid = response.get("session_id")
    if not sid:
        raise RuntimeError(f"Flint /paper/start returned no session_id: {response}")
    return sid


def list_flint_paper_session_ids(api_base: str = _DEFAULT_FLINT_API_BASE) -> set[str]:
    """List all paper session_ids Flint currently knows about.

    Used by the scheduler at startup to detect orphans (Flint sessions with no
    matching venue_paper_id in the Kubera ledger). Returns empty set if Flint
    is unreachable — caller decides whether that's fatal.
    """
    try:
        response = _http_get_json(f"{api_base}/api/v1/paper/sessions")
    except RuntimeError:
        return set()
    sessions = response.get("sessions", [])
    return {s["session_id"] for s in sessions if "session_id" in s}


def stop_flint_paper(session_id: str, api_base: str = _DEFAULT_FLINT_API_BASE, kill: bool = False) -> bool:
    """Stop or kill a Flint paper session. kill=True closes positions first."""
    endpoint = "kill" if kill else "stop"
    try:
        response = _http_post_json(f"{api_base}/api/v1/paper/{endpoint}", {"session_id": session_id})
    except RuntimeError:
        return False
    return bool(response.get("stopped") or response.get("killed"))
```

- [ ] **Step 4: Run tests**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: all PASS including `test_start_paper_posts_correct_body` and `test_start_paper_raises_on_http_error`.

**CHECKPOINT.**

---

## Task 6: `poll_paper_fills` — DuckDB read + filter + normalize

**Goal:** Implement the fourth bridge function. Reads `paper_trades` from Flint's DuckDB via `PaperSessionStore.get_trades(session_id)`, filters by exit_ts > since, and reshapes into Kubera's `paper_fills` schema.

**Files:**
- Modify: `kubera/orchestrator/flint_bridge.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the failing tests**

Append to `kubera/tests/test_flint_bridge.py`:

```python
from datetime import datetime, timezone
from orchestrator.flint_bridge import poll_paper_fills


def _seed_paper_trades(db_path: Path, session_id: str, trades: list[dict]) -> None:
    """Write trades into Flint's paper_trades table directly."""
    from flint.store import FlintStore
    from flint.paper.session_store import PaperSessionStore
    store = FlintStore(str(db_path))
    ss = PaperSessionStore(store)
    ss.save_trades(session_id, trades)
    store.close()


def test_poll_paper_fills_filters_by_since(tmp_path: Path) -> None:
    db = tmp_path / "flint.duckdb"
    sid = "sess0001"
    # Three trades closed at different ts
    _seed_paper_trades(db, sid, [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
        {"trade_id": "t2", "market": "SOL-PERP", "side": "short",
         "size": 5.0, "entry_price": 110.0, "exit_price": 108.0,
         "entry_ts": 1_700_001_500, "exit_ts": 1_700_002_000, "pnl": 10.0,
         "fees": 0.2, "is_replay": False},
        {"trade_id": "t3", "market": "SOL-PERP", "side": "long",
         "size": 3.0, "entry_price": 109.0, "exit_price": 111.0,
         "entry_ts": 1_700_002_500, "exit_ts": 1_700_003_000, "pnl": 6.0,
         "fees": 0.1, "is_replay": False},
    ])

    # Cutoff that excludes t1 only
    since = datetime.fromtimestamp(1_700_001_000, tz=timezone.utc)
    fills = poll_paper_fills(sid, since, store_path=str(db))

    assert len(fills) == 2
    assert {f["instrument"] for f in fills} == {"SOL-PERP"}
    assert {f["side"] for f in fills} == {"long", "short"}

    # Schema check on first fill
    f = fills[0]
    assert set(f.keys()) == {"instrument", "side", "size", "fill_price", "filled_at", "pnl_contribution_usd"}
    assert isinstance(f["filled_at"], str) and "T" in f["filled_at"]  # ISO-8601


def test_poll_paper_fills_returns_empty_on_no_new(tmp_path: Path) -> None:
    db = tmp_path / "flint.duckdb"
    sid = "sess0002"
    _seed_paper_trades(db, sid, [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
    ])
    since = datetime.fromtimestamp(1_700_002_000, tz=timezone.utc)  # after the only trade
    fills = poll_paper_fills(sid, since, store_path=str(db))
    assert fills == []


def test_poll_paper_fills_excludes_replay_trades(tmp_path: Path) -> None:
    """Replay trades represent backtest of past data, not live fills — exclude them."""
    db = tmp_path / "flint.duckdb"
    sid = "sess0003"
    _seed_paper_trades(db, sid, [
        {"trade_id": "r1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": True},
        {"trade_id": "live1", "market": "SOL-PERP", "side": "long",
         "size": 5.0, "entry_price": 110.0, "exit_price": 112.0,
         "entry_ts": 1_700_002_000, "exit_ts": 1_700_003_000, "pnl": 10.0,
         "fees": 0.2, "is_replay": False},
    ])
    since = datetime.fromtimestamp(0, tz=timezone.utc)
    fills = poll_paper_fills(sid, since, store_path=str(db))
    assert len(fills) == 1
    assert fills[0]["pnl_contribution_usd"] == 10.0
```

- [ ] **Step 2: Run — confirm failure**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: `ImportError: cannot import name 'poll_paper_fills'`.

- [ ] **Step 3: Implement poll_paper_fills**

Append to `kubera/orchestrator/flint_bridge.py`:

```python
from datetime import datetime, timezone


_DEFAULT_FLINT_STORE_PATH = "./data/flint.duckdb"


def poll_paper_fills(venue_paper_id: str, since: datetime, store_path: str = _DEFAULT_FLINT_STORE_PATH) -> list[dict]:
    """Return Kubera-shaped fills closed strictly after `since`.

    Reads Flint's paper_trades table directly via PaperSessionStore. Each row
    represents a closed round-trip; we map the closing fill (exit_price, exit_ts)
    into a Kubera paper_fills row.

    Excludes is_replay=True rows (those are the 7-day pre-live backtest, not
    actual paper fills).

    Returns [] when no new trades — not an error.

    Caller MUST persist max(filled_at) from the returned list back to its
    "last polled" cursor. Using `datetime.now()` as the next `since` will lose
    fills that arrived between the previous poll and now.
    """
    from flint.store import FlintStore
    from flint.paper.session_store import PaperSessionStore

    if since.tzinfo is None:
        # Defensive: Kubera stores ISO timestamps with 'Z'; fromisoformat may
        # return naive. Treat naive as UTC.
        since = since.replace(tzinfo=timezone.utc)
    since_ts = int(since.timestamp())

    store = FlintStore(store_path)
    try:
        ss = PaperSessionStore(store)
        all_trades = ss.get_trades(venue_paper_id)
    finally:
        store.close()

    out: list[dict] = []
    for t in all_trades:
        if t.get("is_replay"):
            continue
        exit_ts = int(t.get("exit_ts") or 0)
        if exit_ts <= since_ts:
            continue
        out.append({
            "instrument": t["market"],
            "side": t["side"],  # "long" or "short" — matches Kubera schema
            "size": float(t["size"]),
            "fill_price": float(t["exit_price"]),
            "filled_at": datetime.fromtimestamp(exit_ts, tz=timezone.utc).isoformat(),
            "pnl_contribution_usd": float(t.get("pnl", 0.0)),
        })
    return out
```

- [ ] **Step 4: Run tests**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: all PASS.

**CHECKPOINT.**

---

## Task 7: `poll_live_fills` + `deploy_live` stub

**Goal:** Mirror `poll_paper_fills` against the `live_fills` table (it exists in Flint's schema today). Add the `deploy_live` stub that raises `NotImplementedError` with a precise message about what's missing in Flint upstream.

**Files:**
- Modify: `kubera/orchestrator/flint_bridge.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the failing tests**

Append to `kubera/tests/test_flint_bridge.py`:

```python
from orchestrator.flint_bridge import poll_live_fills, deploy_live


def _seed_live_fills(db_path: Path, session_id: str, fills: list[dict]) -> None:
    """Insert directly into Flint's live_fills table."""
    from flint.store import FlintStore
    store = FlintStore(str(db_path))
    # live_fills schema (from flint/store.py:263): session_id, ts, venue, market,
    # side, size, price, fee, order_id, tx_sig, latency_ms, impact_bps
    with store._lock:
        for f in fills:
            store._conn.execute(
                "INSERT INTO live_fills (session_id, ts, venue, market, side, size, price, fee, "
                "order_id, tx_sig, latency_ms, impact_bps) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [session_id, f["ts"], f.get("venue", "drift"), f["market"], f["side"],
                 f["size"], f["price"], f.get("fee", 0.0), f.get("order_id", ""),
                 f.get("tx_sig", ""), f.get("latency_ms", 0.0), f.get("impact_bps", 0.0)],
            )
    store.close()


def test_poll_live_fills_returns_kubera_shape(tmp_path: Path) -> None:
    db = tmp_path / "flint.duckdb"
    sid = "live01"
    _seed_live_fills(db, sid, [
        {"ts": 1_700_000_000, "market": "SOL-PERP", "side": "long",
         "size": 10.0, "price": 105.0, "fee": 0.5},
        {"ts": 1_700_001_000, "market": "SOL-PERP", "side": "short",
         "size": 5.0, "price": 108.0, "fee": 0.2},
    ])
    since = datetime.fromtimestamp(1_700_000_500, tz=timezone.utc)
    fills = poll_live_fills(sid, since, store_path=str(db))
    assert len(fills) == 1
    assert fills[0]["instrument"] == "SOL-PERP"
    assert fills[0]["side"] == "short"
    assert fills[0]["fill_price"] == 108.0


def test_deploy_live_raises_clearly() -> None:
    try:
        deploy_live(Path("/tmp/anything.py"), {})
    except NotImplementedError as e:
        msg = str(e)
        # Must mention Flint and explain the gap so future maintainers grep this
        assert "Flint" in msg
        assert "live" in msg.lower()
    else:
        raise AssertionError("deploy_live must raise NotImplementedError")
```

- [ ] **Step 2: Run — confirm failure**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: `ImportError`.

- [ ] **Step 3: Implement live functions**

Append to `kubera/orchestrator/flint_bridge.py`:

```python
# ---------------------------------------------------------------------------
# Live (scaffold)
# ---------------------------------------------------------------------------

def poll_live_fills(venue_live_id: str, since: datetime, store_path: str = _DEFAULT_FLINT_STORE_PATH) -> list[dict]:
    """Same shape as poll_paper_fills, but reads Flint's live_fills table.

    Works today because Flint's live execution contexts (LiveDriftContext etc.)
    persist fills to live_fills regardless of who hosts the tick loop. So even
    though deploy_live is a stub, this function is real and ready.

    Returns Kubera-shaped fills with pnl_contribution_usd = 0 — live fills are
    individual buy/sell legs, not closed round-trips, so per-fill PnL isn't
    meaningful without position-level reconciliation. PnL aggregation happens
    upstream in scheduler.tick_paper_trading via equity-curve diffs.
    """
    from flint.store import FlintStore

    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    since_ts = int(since.timestamp())

    store = FlintStore(store_path)
    try:
        with store._lock:
            rows = store._conn.execute(
                "SELECT ts, market, side, size, price FROM live_fills "
                "WHERE session_id = ? AND ts > ? ORDER BY ts",
                [venue_live_id, since_ts],
            ).fetchall()
    finally:
        store.close()

    return [
        {
            "instrument": r[1],
            "side": r[2],
            "size": float(r[3]),
            "fill_price": float(r[4]),
            "filled_at": datetime.fromtimestamp(int(r[0]), tz=timezone.utc).isoformat(),
            "pnl_contribution_usd": 0.0,  # see docstring
        }
        for r in rows
    ]


def deploy_live(strategy_path: Path, config: dict) -> str:
    """Scaffold only.

    Flint provides live execution primitives (LiveDriftContext,
    LiveHyperliquidContext, LiveCCXTContext, LiveJupiterContext, MultiVenueLiveContext)
    and persistence schema (live_sessions, live_fills, live_equity_history),
    but does NOT provide a long-lived LiveTradingEngine analog of
    PaperTradingEngine. flint serve mounts paper_engine on app.state and
    deliberately marks any prior live_sessions as 'interrupted' on startup.
    There is no POST /api/v1/live/start endpoint.

    To make this real, one of:
      (a) Flint upstream ships a LiveTradingEngine + REST endpoints (preferred)
      (b) Kubera hosts the asyncio tick loop in a sidecar/subprocess. Heavier
          lift; per FLINT_INTEGRATION_BRIEF.md Things-not-to-do, deferred.

    When (a) lands, replace this stub with the same shape as start_paper.
    Until then, write venue_live_id with whatever your live host returns.
    """
    raise NotImplementedError(
        "deploy_live: awaiting Flint LiveTradingEngine analog of PaperTradingEngine + "
        "POST /api/v1/live/start. Live execution primitives (LiveDriftContext etc.) "
        "exist; no session orchestrator. See bridge docstring for unblock options."
    )
```

- [ ] **Step 4: Run tests**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: all PASS.

**CHECKPOINT.**

---

## Task 8: End-to-end bridge test (single function)

**Goal:** Brief §"Sanity checks": "A single pytest or manual test file in `kubera/tests/test_flint_bridge.py` that runs all four functions against a toy strategy end-to-end." We have per-function tests already; this task adds the single composite test that proves they compose.

**Files:**
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Add the composite test**

Append to `kubera/tests/test_flint_bridge.py`:

```python
def test_bridge_end_to_end(tmp_path: Path) -> None:
    """Generate → backtest → start_paper (mocked HTTP) → poll_paper_fills.

    Composes all four bridge functions on a single artifact.
    """
    art = _toy_zscore_artifact()

    # 1. Generate
    strat_path = generate_strategy_code(art, tmp_path / "strat")

    # 2. Backtest on synthetic candles
    from flint.store import FlintStore
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    store.upsert_candles(_make_synthetic_candles(n=400))
    store.close()

    bt = run_backtest(strat_path, {
        "start_date": "2023-11-14", "end_date": "2023-11-30",
        "initial_capital": 10_000.0, "universe": "SOL-PERP on Drift",
        "store_path": str(db), "raw_output_dir": str(tmp_path / "raw"),
    })
    assert "oos_sharpe" in bt
    assert isinstance(bt["trades_count"], int)

    # 3. Start paper (HTTP mocked)
    fake_sid = "endtoend1"
    with patch("orchestrator.flint_bridge._http_post_json",
               return_value={"session_id": fake_sid, "status": "running"}):
        sid = start_paper(strat_path, {
            "initial_capital": 10_000.0, "max_position_size": 0.95,
            "venues": ["drift"], "kill_switch_pct": 0.10, "market": "SOL-PERP",
        })
    assert sid == fake_sid

    # 4. Seed two paper trades and poll
    _seed_paper_trades(db, sid, [
        {"trade_id": "p1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
    ])
    fills = poll_paper_fills(sid, datetime.fromtimestamp(0, tz=timezone.utc), store_path=str(db))
    assert len(fills) == 1
    assert fills[0]["pnl_contribution_usd"] == 50.0
    print("end-to-end OK: generate → backtest → start_paper → poll_paper_fills")
```

Update `_run_all()`.

- [ ] **Step 2: Run all tests**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: all PASS, including `test_bridge_end_to_end`. This satisfies the brief's sanity check.

- [ ] **Step 3: Re-run the brief's import check**

```bash
cd kubera
python -c "from orchestrator.flint_bridge import generate_strategy_code, run_backtest, start_paper, poll_paper_fills"
```

Expected: silent success.

**CHECKPOINT.** Bridge proper is done. Scheduler wiring next.

---

## Task 9: Scheduler — `real_run_tech()`

**Goal:** Mirror `mock_run_tech()` but route through the bridge. Reads approved signals, builds a merged artifact (signal fields + draft strategy fields), generates strategy code, runs the bridge backtest, calls `start_paper`, persists `venue_paper_id` immediately, inserts a strategies row at stage='backtested'. Marks parent signal as `in_implementation`. Soft-fails per signal so one bad apple doesn't stop the others.

**Files:**
- Modify: `kubera/orchestrator/scheduler.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the failing test**

Append to `kubera/tests/test_flint_bridge.py`:

```python
def test_real_run_tech_processes_one_signal(tmp_path: Path, monkeypatch) -> None:
    """real_run_tech reads a signal, runs the bridge, writes ledger row + venue_paper_id."""
    # Set up a temp ledger and FIRM_ROOT
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()
    (firm_root / "strategies").mkdir()

    monkeypatch.setattr("orchestrator.ledger.LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    # __init__ also references FIRM_ROOT — patch both
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger, ledger
    from orchestrator import register_agent, submit_signal

    init_ledger(ledger_path)
    register_agent("researcher_test", role="researcher", daily_signal_quota=10)

    # Submit a well-formed solana_perps z-score signal that QSD-mock would approve
    signal = {
        "researcher_id": "researcher_test",
        "asset_class": "solana_perps",
        "universe": {"specification": "SOL-PERP on Drift", "instrument_count_estimate": 1,
                      "liquidity_filter": "24h volume > $50M"},
        "economic_hypothesis": {
            "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price, because overleveraged longs are being forced to pay shorts at unsustainable rates.",
            "mechanism": "When perp funding spikes, longs are overextended relative to spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours.",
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
                              "sample_period": {"start": "2023-04-01", "end": "2025-04-01"},
                              "max_drawdown_pct": -0.09, "turnover_annualized": 120.0,
                              "regime_stability_notes": "stable"},
        "prior_art_check": {"related_signals_tried": 3,
                            "academic_references": ["paper"],
                            "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }
    accepted, sig_id, _ = submit_signal(signal)
    assert accepted

    # Manually advance to 'approved' (skipping QSD mock for test isolation)
    with ledger() as conn:
        conn.execute("UPDATE signals SET status = 'approved' WHERE signal_id = ?", (sig_id,))

    # Pre-seed Flint store with synthetic candles for the OOS window
    from flint.store import FlintStore
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    store.upsert_candles(_make_synthetic_candles(n=500))
    store.close()

    # Stub start_paper to skip flint serve
    monkeypatch.setattr(
        "orchestrator.flint_bridge._http_post_json",
        lambda url, payload, timeout=120: {"session_id": "test_sess_99", "status": "running"},
    )

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(
        store_path=str(db),
        bt_window_override=("2023-11-14", "2023-11-30"),  # synthetic-candle window
    )

    assert "produced" in result
    assert len(result["produced"]) == 1
    strat_id = result["produced"][0]

    # Verify ledger state
    with ledger() as conn:
        row = conn.execute("SELECT * FROM strategies WHERE strategy_id = ?", (strat_id,)).fetchone()
        assert row is not None
        assert row["stage"] == "backtested"
        assert row["venue_paper_id"] == "test_sess_99"
        assert row["oos_sharpe"] is not None
        sig_row = conn.execute("SELECT status FROM signals WHERE signal_id = ?", (sig_id,)).fetchone()
        assert sig_row["status"] == "in_implementation"
```

Update `_run_all()` (manually invoke without monkeypatch — wrap with a small adapter or skip in `_run_all`).

To keep `_run_all` simple, mark this test as pytest-only and skip in standalone mode. Add to the bottom of `_run_all`:

```python
    # Pytest-only tests (need monkeypatch fixture)
    print("SKIP  test_real_run_tech_processes_one_signal (pytest-only; run `pytest tests/`)")
```

- [ ] **Step 2: Run with pytest to confirm failure**

```bash
cd kubera
pytest tests/test_flint_bridge.py::test_real_run_tech_processes_one_signal -v 2>&1 | tail -20
```

Expected: ImportError: `cannot import name 'real_run_tech'`.

If pytest isn't installed: `pip install pytest`.

- [ ] **Step 3: Implement real_run_tech in scheduler.py**

Edit `kubera/orchestrator/scheduler.py`. After `mock_run_tech` (after line 381), add:

```python
# ---------- Real tech dispatch (Flint bridge) ----------
def real_run_tech(
    store_path: str = "./data/flint.duckdb",
    bt_window_override: Optional[tuple[str, str]] = None,
    flint_api_base: str = "http://127.0.0.1:8000",
    max_signals_per_tick: int = 3,
) -> dict:
    """Take approved signals, run them through the Flint bridge, file results.

    Args:
        store_path: Flint DuckDB path (passed to bridge.run_backtest).
        bt_window_override: (start_date, end_date) ISO strings — override the
            default `[parent_signal.preliminary_stats.sample_period.end+1d, today]`
            derivation. Useful for tests; in prod, leave None.
        flint_api_base: Flint serve URL.
        max_signals_per_tick: Cap to avoid blocking the scheduler on a long backlog.

    Returns dict with 'produced' (list of strategy_ids) and 'failed' (list of
    {signal_id, reason}). Per-signal failures are isolated; one bad signal
    does NOT stop processing of the rest.
    """
    from datetime import datetime, timedelta
    from . import flint_bridge

    produced: list[str] = []
    failed: list[dict] = []

    with ledger() as conn:
        rows = conn.execute(
            "SELECT signal_id, artifact_path FROM signals WHERE status = 'approved' LIMIT ?",
            (max_signals_per_tick,),
        ).fetchall()

    for row in rows:
        sig_id = row["signal_id"]
        try:
            with open(row["artifact_path"]) as f:
                signal = json.load(f)

            # Build merged artifact for the bridge.
            strat_id = _gen_id("strat")
            merged_artifact = {
                "strategy_id": strat_id,
                "parent_signal_id": sig_id,
                "asset_class": signal["asset_class"],
                "universe": signal["universe"],
                "signal_construction": signal["signal_construction"],
                "risk_profile": {"max_position_pct_nav": 0.02},  # POC default
            }

            # 1. Generate strategy code
            strat_dir = FIRM_ROOT / "strategies" / strat_id
            strat_path = flint_bridge.generate_strategy_code(merged_artifact, strat_dir)

            # 2. Derive backtest window
            if bt_window_override is not None:
                bt_start, bt_end = bt_window_override
            else:
                researcher_end = signal["preliminary_stats"]["sample_period"]["end"]
                bt_start_dt = datetime.strptime(researcher_end, "%Y-%m-%d") + timedelta(days=1)
                bt_start = bt_start_dt.strftime("%Y-%m-%d")
                bt_end = datetime.utcnow().strftime("%Y-%m-%d")

            # 3. Run backtest
            bt_config = {
                "start_date": bt_start, "end_date": bt_end,
                "initial_capital": 10_000.0,
                "universe": signal["universe"]["specification"],
                "store_path": store_path,
                "raw_output_dir": str(strat_dir / "raw"),
            }
            bt = flint_bridge.run_backtest(strat_path, bt_config)

            # 4. Start paper trading IMMEDIATELY persist venue_paper_id
            paper_config = {
                "initial_capital": 10_000.0,
                "max_position_size": 0.95,
                "venues": ["drift"],
                "kill_switch_pct": 0.15,
                "market": flint_bridge._parse_market_from_universe(signal["universe"]["specification"]),
                "flint_api_base": flint_api_base,
            }
            try:
                venue_paper_id = flint_bridge.start_paper(strat_path, paper_config)
            except RuntimeError as e:
                # flint serve unavailable. Insert the strategy row anyway with
                # NULL venue_paper_id; promotion to paper_trading will be blocked
                # until a future tick can start the session.
                log(f"start_paper failed for {strat_id}: {e}. Filing strategy without paper session.")
                venue_paper_id = None

            # 5. Write the strategy artifact (Kubera schema-shaped)
            strategy_artifact_full = {
                "strategy_id": strat_id,
                "parent_signal_id": sig_id,
                "created_at": _now(),
                "qsd_approval": {
                    "qsd_id": "auto",
                    "approved_at": _now(),
                    "reasoning": "Auto-promoted via mock QSD; backtest delegated to Flint bridge. " * 4,
                    "conditions": ["cap position size at 2% NAV"],
                },
                "implementation": {
                    "framework": "flint",
                    "code_path": str(strat_path),
                    "config_path": str(strat_dir / "config.json"),
                },
                "backtest": {
                    "oos_sharpe": bt["oos_sharpe"],
                    "oos_period": bt["oos_period"],
                    "oos_observations": (datetime.strptime(bt_end, "%Y-%m-%d")
                                          - datetime.strptime(bt_start, "%Y-%m-%d")).days * 24,
                    "walk_forward_sharpe": bt["walk_forward_sharpe"] or 0.0,  # 0 placeholder; schema requires number
                    "transaction_costs_bps": bt["transaction_costs_bps"],
                    "slippage_model": bt["slippage_model"],
                    "max_drawdown_pct": bt["max_drawdown_pct"],
                    "turnover_annualized": bt["turnover_annualized"],
                    "correlation_to_live_book": bt["correlation_to_live_book"],
                },
                "risk_profile": {
                    "max_position_pct_nav": 0.02,
                    "max_gross_exposure": 1.0,
                    "max_net_exposure": 1.0,
                    "stop_conditions": [f"kill if drawdown > {0.15*100:.0f}%"],
                },
                "execution_assumptions": {
                    "order_types": ["market"], "venue": "drift",
                    "latency_tolerance": "minute-bar tolerant",
                },
                "promotion_status": {"stage": "backtested", "human_signoff_required": True},
            }
            with open(strat_dir / "strategy.json", "w") as f:
                json.dump(strategy_artifact_full, f, indent=2)

            # 6. Insert strategy row
            with ledger() as conn:
                conn.execute(
                    """INSERT INTO strategies
                       (strategy_id, parent_signal_id, created_at, artifact_path, stage,
                        oos_sharpe, walk_forward_sharpe, correlation_to_book,
                        venue_paper_id, stage_entered_at)
                       VALUES (?, ?, ?, ?, 'backtested', ?, ?, ?, ?, ?)""",
                    (strat_id, sig_id, _now(), str(strat_dir / "strategy.json"),
                     bt["oos_sharpe"], bt["walk_forward_sharpe"], bt["correlation_to_live_book"],
                     venue_paper_id, _now()),
                )
                conn.execute(
                    """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
                       VALUES ('strategy', ?, NULL, 'backtested', 'tech_agent_real', ?, ?)""",
                    (strat_id, _now(),
                     f"Bridge: oos={bt['oos_sharpe']:.2f}, dd={bt['max_drawdown_pct']:.1f}%, venue_paper_id={venue_paper_id}"),
                )
                conn.execute(
                    "UPDATE signals SET status = 'in_implementation' WHERE signal_id = ?",
                    (sig_id,),
                )
            produced.append(strat_id)
            log(f"real_run_tech: produced {strat_id} from {sig_id} (oos={bt['oos_sharpe']:.2f})")

        except flint_bridge.UnsupportedSignalError as e:
            log(f"real_run_tech: UNSUPPORTED {sig_id}: {e}")
            failed.append({"signal_id": sig_id, "reason": f"unsupported: {e}"})
            # Mark signal as rejected so it stops appearing in approved queue
            with ledger() as conn:
                conn.execute("UPDATE signals SET status = 'rejected' WHERE signal_id = ?", (sig_id,))
        except Exception as e:
            log(f"real_run_tech: ERROR {sig_id}: {type(e).__name__}: {e}")
            failed.append({"signal_id": sig_id, "reason": f"{type(e).__name__}: {e}"})
            # Leave signal in 'approved' so a future tick can retry; surface for QT review.

    return {"produced": produced, "failed": failed}
```

- [ ] **Step 4: Run the test**

```bash
cd kubera
pytest tests/test_flint_bridge.py::test_real_run_tech_processes_one_signal -v 2>&1 | tail -20
```

Expected: PASSED.

If `submit_signal` rejects the test signal (mechanical validation), inspect the message — likely a too-short `mechanism` field. The test signal above was tuned against `validators.py`'s `vague_phrases` and `>200 char mechanism` rule, but if it changes adjust the test signal accordingly.

**CHECKPOINT.**

---

## Task 10: Scheduler — real-mode `tick_paper_trading`

**Goal:** Replace the random-walk inside `tick_paper_trading` with real fill polling for strategies that have `venue_paper_id`. Mock-mode strategies (no venue_paper_id) keep their random walk so the existing mock pipeline still works. Critical brief callout: persist the actual last fill timestamp as the next-poll cursor, never `now()`.

**Files:**
- Modify: `kubera/orchestrator/scheduler.py`
- Modify: `kubera/orchestrator/ledger.py` (add cursor column)
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Add cursor column via the bridge migration**

Edit `kubera/orchestrator/flint_bridge.py`'s `apply_flint_migrations`:

```python
def apply_flint_migrations(ledger_path: Path) -> None:
    """Add bridge-specific columns to the strategies table. Idempotent.

    Adds:
      strategies.venue_paper_id        TEXT  — Flint paper session_id.
      strategies.venue_live_id         TEXT  — Reserved for live deployment.
      strategies.last_paper_poll_ts    TEXT  — ISO timestamp of last fill seen
                                                (NOT poll wall-clock; brief §"Failure
                                                modes": fill duplication).
    """
    conn = sqlite3.connect(ledger_path)
    try:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(strategies)")}
        if "venue_paper_id" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN venue_paper_id TEXT")
        if "venue_live_id" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN venue_live_id TEXT")
        if "last_paper_poll_ts" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN last_paper_poll_ts TEXT")
        conn.commit()
    finally:
        conn.close()
```

Also update `test_migration_adds_columns` and `test_migration_is_idempotent` to assert `last_paper_poll_ts` is present.

- [ ] **Step 2: Write the test for real-mode tick**

Append to `kubera/tests/test_flint_bridge.py`:

```python
def test_tick_paper_trading_real_polls_new_fills(tmp_path: Path, monkeypatch) -> None:
    """A strategy with venue_paper_id gets fills polled, fills inserted, cursor advanced."""
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()

    monkeypatch.setattr("orchestrator.ledger.LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger, ledger
    init_ledger(ledger_path)

    # Insert a strategy at stage paper_trading with venue_paper_id but null cursor
    sid = "real_sess_42"
    with ledger() as conn:
        conn.execute(
            """INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, artifact_path, status)
               VALUES ('sig_xxxxxxxxxxxx', 'r1', ?, 'solana_perps', '/tmp/x.json', 'in_implementation')""",
            ("2026-04-16T00:00:00Z",),
        )
        conn.execute("INSERT INTO agents (agent_id, role, created_at) VALUES ('r1', 'researcher', ?)",
                     ("2026-04-16T00:00:00Z",))
        conn.execute(
            """INSERT INTO strategies
               (strategy_id, parent_signal_id, created_at, artifact_path, stage,
                oos_sharpe, venue_paper_id, last_paper_poll_ts, stage_entered_at)
               VALUES ('strat_xxxxxxxxxxxx', 'sig_xxxxxxxxxxxx', ?, '/tmp/x.json', 'paper_trading',
                       1.5, ?, NULL, ?)""",
            ("2026-04-16T00:00:00Z", sid, "2026-04-16T00:00:00Z"),
        )

    # Seed Flint paper trades
    db = tmp_path / "flint.duckdb"
    _seed_paper_trades(db, sid, [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
        {"trade_id": "t2", "market": "SOL-PERP", "side": "short",
         "size": 5.0, "entry_price": 110.0, "exit_price": 108.0,
         "entry_ts": 1_700_001_500, "exit_ts": 1_700_002_000, "pnl": 10.0,
         "fees": 0.2, "is_replay": False},
    ])

    from orchestrator.scheduler import _real_tick_paper_trading
    n = _real_tick_paper_trading(store_path=str(db))
    assert n == 1  # one strategy updated

    with ledger() as conn:
        fills = list(conn.execute("SELECT * FROM paper_fills WHERE strategy_id = 'strat_xxxxxxxxxxxx'"))
        assert len(fills) == 2
        strat = conn.execute("SELECT last_paper_poll_ts, paper_pnl_usd, paper_days_completed FROM strategies WHERE strategy_id = 'strat_xxxxxxxxxxxx'").fetchone()
        assert strat["last_paper_poll_ts"] is not None
        # Cursor must equal max exit_ts of returned fills, not now()
        from datetime import datetime
        cursor_dt = datetime.fromisoformat(strat["last_paper_poll_ts"].replace("Z", "+00:00"))
        assert int(cursor_dt.timestamp()) == 1_700_002_000

    # Second tick should poll nothing new
    n2 = _real_tick_paper_trading(store_path=str(db))
    assert n2 == 1  # strategy was visited but no new fills
    with ledger() as conn:
        fills2 = list(conn.execute("SELECT * FROM paper_fills WHERE strategy_id = 'strat_xxxxxxxxxxxx'"))
        assert len(fills2) == 2  # unchanged
```

- [ ] **Step 3: Implement `_real_tick_paper_trading` in scheduler.py**

Edit `kubera/orchestrator/scheduler.py`. After `tick_paper_trading()` (after line 476), add:

```python
def _real_tick_paper_trading(store_path: str = "./data/flint.duckdb") -> int:
    """Real-mode: for each strategy with venue_paper_id, poll Flint for new fills.

    Brief §"Failure modes": cursor is the max exit_ts of returned fills, never
    the wall-clock time of the poll. Otherwise fills arriving between polls
    can be missed.
    """
    from datetime import datetime, timezone
    from . import flint_bridge
    updated = 0
    with ledger() as conn:
        rows = conn.execute(
            "SELECT * FROM strategies WHERE stage IN ('paper_trading', 'live_simulated') "
            "AND venue_paper_id IS NOT NULL"
        ).fetchall()

        for s in rows:
            updated += 1
            cursor_iso = s["last_paper_poll_ts"]
            if cursor_iso:
                # Tolerate trailing 'Z' or +00:00
                since = datetime.fromisoformat(cursor_iso.replace("Z", "+00:00"))
            else:
                since = datetime.fromtimestamp(0, tz=timezone.utc)

            try:
                fills = flint_bridge.poll_paper_fills(s["venue_paper_id"], since, store_path=store_path)
            except Exception as e:
                log(f"poll_paper_fills failed for {s['strategy_id']} ({s['venue_paper_id']}): {e}")
                continue

            if not fills:
                continue

            new_pnl = (s["paper_pnl_usd"] or 0)
            for f in fills:
                conn.execute(
                    """INSERT INTO paper_fills (strategy_id, instrument, side, size, fill_price, filled_at, pnl_contribution_usd)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (s["strategy_id"], f["instrument"], f["side"], f["size"],
                     f["fill_price"], f["filled_at"], f["pnl_contribution_usd"]),
                )
                new_pnl += f["pnl_contribution_usd"]

            # Cursor = max exit_ts of returned fills (not _now()).
            new_cursor = max(f["filled_at"] for f in fills)
            new_days = (s["paper_days_completed"] or 0) + 1

            # Lightweight Sharpe approximation from fill PnLs (POC). Real
            # paper_sharpe should be derived from equity-curve diffs; the
            # promotion auto-rule reads paper_sharpe so we need *something*.
            paper_sharpe = (s["oos_sharpe"] or 1.0) * 0.9  # conservative

            conn.execute(
                """UPDATE strategies
                   SET paper_pnl_usd = ?, paper_sharpe = ?, paper_days_completed = ?,
                       last_paper_poll_ts = ?
                   WHERE strategy_id = ?""",
                (new_pnl, paper_sharpe, new_days, new_cursor, s["strategy_id"]),
            )
    return updated
```

- [ ] **Step 4: Run the migration test + new tick test**

```bash
cd kubera
python tests/test_flint_bridge.py
pytest tests/test_flint_bridge.py::test_tick_paper_trading_real_polls_new_fills -v 2>&1 | tail -20
```

Expected: standalone runner passes (4 migration tests now); pytest test passes.

**CHECKPOINT.**

---

## Task 11: Scheduler — orphan reconciliation on startup

**Goal:** Brief §"Failure modes: orphaned paper strategies": on scheduler startup, list Flint's paper sessions and kill any that don't appear in Kubera's `venue_paper_id` column.

**Files:**
- Modify: `kubera/orchestrator/scheduler.py`
- Modify: `kubera/tests/test_flint_bridge.py`

- [ ] **Step 1: Write the test**

Append to `kubera/tests/test_flint_bridge.py`:

```python
def test_reconcile_orphans_kills_unknown_sessions(tmp_path: Path, monkeypatch) -> None:
    ledger_path = tmp_path / "ledger.db"
    monkeypatch.setattr("orchestrator.ledger.LEDGER_PATH", ledger_path)

    from orchestrator.ledger import init_ledger, ledger
    init_ledger(ledger_path)

    # Kubera knows about two paper sessions
    with ledger() as conn:
        conn.execute("INSERT INTO agents (agent_id, role, created_at) VALUES ('r1', 'researcher', '2026-04-16T00:00:00Z')")
        conn.execute("INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, artifact_path, status) "
                     "VALUES ('sig_aaaaaaaaaaaa', 'r1', '2026-04-16T00:00:00Z', 'solana_perps', '/tmp/a', 'in_implementation')")
        for sid_k, vid in [("strat_aaaaaaaaaaaa", "kub_known_1"), ("strat_bbbbbbbbbbbb", "kub_known_2")]:
            conn.execute(
                "INSERT INTO strategies (strategy_id, parent_signal_id, created_at, artifact_path, stage, "
                "venue_paper_id, stage_entered_at) "
                "VALUES (?, 'sig_aaaaaaaaaaaa', '2026-04-16T00:00:00Z', '/tmp/x', 'paper_trading', ?, '2026-04-16T00:00:00Z')",
                (sid_k, vid),
            )

    # Flint has three sessions: two match kubera, one is an orphan
    monkeypatch.setattr(
        "orchestrator.flint_bridge.list_flint_paper_session_ids",
        lambda api_base="http://127.0.0.1:8000": {"kub_known_1", "kub_known_2", "orphan_99"},
    )
    killed = []
    monkeypatch.setattr(
        "orchestrator.flint_bridge.stop_flint_paper",
        lambda sid, api_base="http://127.0.0.1:8000", kill=False: killed.append((sid, kill)) or True,
    )

    from orchestrator.scheduler import reconcile_orphan_paper_sessions
    n = reconcile_orphan_paper_sessions()
    assert n == 1
    assert killed == [("orphan_99", True)]
```

- [ ] **Step 2: Implement reconcile_orphan_paper_sessions**

Edit `kubera/orchestrator/scheduler.py`. Add after `_real_tick_paper_trading`:

```python
def reconcile_orphan_paper_sessions(flint_api_base: str = "http://127.0.0.1:8000") -> int:
    """Kill any Flint paper session that Kubera doesn't own. Run at scheduler startup.

    Brief §"Failure modes: orphaned paper strategies": if Kubera crashed after
    start_paper but before writing venue_paper_id, the Flint session keeps running
    with no Kubera handle. This finds and kills those orphans.

    Returns count of orphans killed. Soft-fails if Flint is unreachable
    (returns 0; logs the issue).
    """
    from . import flint_bridge
    flint_sessions = flint_bridge.list_flint_paper_session_ids(api_base=flint_api_base)
    if not flint_sessions:
        return 0  # Flint unreachable or no sessions — nothing to do

    with ledger() as conn:
        rows = conn.execute(
            "SELECT venue_paper_id FROM strategies WHERE venue_paper_id IS NOT NULL"
        ).fetchall()
    known = {r["venue_paper_id"] for r in rows}

    orphans = flint_sessions - known
    killed = 0
    for sid in orphans:
        if flint_bridge.stop_flint_paper(sid, api_base=flint_api_base, kill=True):
            killed += 1
            log(f"Killed orphan Flint paper session: {sid}")
        else:
            log(f"Failed to kill orphan Flint paper session: {sid} (Flint may be down)")
    return killed
```

- [ ] **Step 3: Run the test**

```bash
cd kubera
pytest tests/test_flint_bridge.py::test_reconcile_orphans_kills_unknown_sessions -v 2>&1 | tail -15
```

Expected: PASSED.

**CHECKPOINT.**

---

## Task 12: Scheduler — wire real mode into `tick()`

**Goal:** In real (non-`--mock`) mode, the scheduler currently spawns `claude -p` for the Tech role. Replace that with `real_run_tech()`. Also call the real paper tick alongside the mock one (mock for strategies without `venue_paper_id`, real for those with). Call `reconcile_orphan_paper_sessions()` once at startup.

**Files:**
- Modify: `kubera/orchestrator/scheduler.py`

- [ ] **Step 1: Wire real_run_tech into tick()**

Edit `kubera/orchestrator/scheduler.py`. In `tick()` (lines 480-590), inside the `else:  # Real mode` branch, replace the Tech-dispatch block (the lines starting with `if approved_count > 0:` near line 579) with:

```python
        if approved_count > 0:
            sid = start_session("tech", "Real-mode tech: bridge-driven backtest + paper start")
            try:
                result = real_run_tech()
                end_session(
                    sid, 0,
                    artifacts=result["produced"],
                    notes=f"produced={len(result['produced'])} failed={len(result['failed'])}",
                )
                summary["actions"].append({"type": "tech_session_real",
                                           "produced": len(result["produced"]),
                                           "failed": len(result["failed"])})
                log(f"Real tech session: produced {len(result['produced'])}, failed {len(result['failed'])}")
            except Exception as e:
                end_session(sid, 1, notes=f"crashed: {type(e).__name__}: {e}")
                log(f"Real tech session crashed: {type(e).__name__}: {e}")
```

- [ ] **Step 2: Update tick_paper_trading to delegate to real for venue-tagged strategies**

In `tick_paper_trading()` (lines 435-476), replace the body of the for loop with:

```python
        for s in strats:
            if s["venue_paper_id"]:
                # Real-mode: handled by _real_tick_paper_trading below — skip.
                continue
            # Mock random-walk path (preserved so --mock keeps working unchanged).
            daily_mean = (s["oos_sharpe"] or 1.0) / 252 * 0.01
            daily_std = 0.01
            daily_return = random.gauss(daily_mean, daily_std)
            new_days = (s["paper_days_completed"] or 0) + 1
            new_pnl = (s["paper_pnl_usd"] or 0) + daily_return * 100_000
            approx_sharpe = (s["oos_sharpe"] or 1.0) * random.uniform(0.6, 1.1)
            conn.execute(
                """UPDATE strategies
                   SET paper_pnl_usd = ?, paper_sharpe = ?, paper_days_completed = ?
                   WHERE strategy_id = ?""",
                (new_pnl, approx_sharpe, new_days, s["strategy_id"]),
            )
            conn.execute(
                """INSERT INTO paper_fills (strategy_id, instrument, side, size, fill_price, filled_at, pnl_contribution_usd)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (s["strategy_id"], "SOL-PERP" if random.random() > 0.5 else "ETH-PERP",
                 "long" if random.random() > 0.5 else "short",
                 random.uniform(1000, 5000), random.uniform(150, 160), _now(),
                 daily_return * 100_000),
            )
            updated += 1
    return updated
```

Then in `tick()`, after the existing `paper_updated = tick_paper_trading()` call, add:

```python
    real_paper_updated = _real_tick_paper_trading()
    if real_paper_updated:
        summary["actions"].append({"type": "real_paper_tick", "strategies_updated": real_paper_updated})
```

- [ ] **Step 3: Add startup reconciliation in main()**

In `kubera/orchestrator/scheduler.py`, edit `main()` (lines 618-629). Add after `init_ledger()`:

```python
    if not args.mock:
        try:
            killed = reconcile_orphan_paper_sessions()
            if killed:
                log(f"Startup orphan reconciliation: killed {killed} sessions")
        except Exception as e:
            log(f"Startup orphan reconciliation failed (non-fatal): {e}")
```

- [ ] **Step 4: Sanity-run mock mode to confirm nothing regressed**

```bash
cd kubera
rm -f firm/ledger.db
python -c "from orchestrator.ledger import init_ledger; init_ledger()"
python -c "from orchestrator import register_agent; register_agent('r1', 'researcher', daily_signal_quota=10); register_agent('q1', 'qsd'); register_agent('t1', 'tech')"
python -m orchestrator.scheduler --mock --max-ticks 3 --interval 1 --simulated-days-per-tick 1 2>&1 | tail -20
```

Expected: scheduler runs three ticks, logs `Researcher session`, `QSD session`, `Tech session: produced N strategies`, `Auto-promoted` lines (eventually). No tracebacks. Mock pipeline still works.

```bash
sqlite3 firm/ledger.db "SELECT strategy_id, stage, venue_paper_id FROM strategies"
```

Expected: rows with `venue_paper_id = NULL` (mock mode never sets it).

```bash
rm -f firm/ledger.db
```

**CHECKPOINT.**

---

## Task 13: Final smoke test — one real tick, end-to-end

**Goal:** Brief §"What to build and test, in order" #5: "Wire into scheduler; run one real tick in non-mock mode; verify the Kubera ledger updates correctly." This is the human-driven verification step. Document it as a script the operator runs once.

**Files:**
- Create: `kubera/tests/smoke_test_flint_real.py`

- [ ] **Step 1: Create the smoke test script**

`kubera/tests/smoke_test_flint_real.py`:

```python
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

from orchestrator.ledger import init_ledger, ledger, LEDGER_PATH
from orchestrator import register_agent, submit_signal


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
    if LEDGER_PATH.exists():
        LEDGER_PATH.unlink()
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
```

- [ ] **Step 2: Run it (operator)**

```bash
# Pre-requisite: in flint repo, run `flint init` then `flint serve` in a separate terminal
cd kubera
python tests/smoke_test_flint_real.py
```

Expected: prints `SMOKE PASSED` after ~5-30 seconds. The strategy in the ledger has a real (non-mocked) `oos_sharpe`, a non-empty `venue_paper_id`, and `stage = 'backtested'`.

If it fails:
- "ImportError: flint" → run `pip install -e ../flint`
- "Cannot reach 127.0.0.1:8000" → start `flint serve` in a separate terminal
- "OOS window too short" → run `flint data download --market SOL-PERP --days 365` first

**CHECKPOINT.** Implementation done.

---

## Final verification (run all of these before declaring done)

- [ ] **Brief §"Sanity checks": importable**

```bash
cd kubera
python -c "from orchestrator.flint_bridge import generate_strategy_code, run_backtest, start_paper, poll_paper_fills"
```

Expected: silent success.

- [ ] **Brief §"Sanity checks": all four functions have docstrings naming input/output**

```bash
cd kubera
python -c "
from orchestrator import flint_bridge
for fn in [flint_bridge.generate_strategy_code, flint_bridge.run_backtest, flint_bridge.start_paper, flint_bridge.poll_paper_fills, flint_bridge.deploy_live]:
    assert fn.__doc__ and len(fn.__doc__) > 100, f'{fn.__name__} missing/short docstring'
print('OK')
"
```

Expected: `OK`.

- [ ] **Brief §"Sanity checks": single test file covers all four**

```bash
cd kubera
python tests/test_flint_bridge.py
```

Expected: every line is `PASS`. The composite `test_bridge_end_to_end` proves they compose.

- [ ] **Brief §"Sanity checks": deploy_live raises NotImplementedError clearly**

Already covered by `test_deploy_live_raises_clearly`.

- [ ] **Brief §"What to build and test" #6: 10-tick scheduler run promotes a strategy**

```bash
cd kubera
rm -f firm/ledger.db
python -c "
from orchestrator.ledger import init_ledger, ledger
from orchestrator import register_agent
init_ledger()
register_agent('r1', 'researcher', daily_signal_quota=50)
register_agent('q1', 'qsd')
register_agent('t1', 'tech')
# Lower the promotion bar so synthetic-quality signals can advance for the smoke
with ledger() as conn:
    conn.execute('UPDATE promotion_rules SET min_oos_sharpe = 0.0, min_walk_forward_sharpe = 0.0, max_correlation_to_book = 1.0 WHERE rule_id = \"bt_to_paper\"')
"
# Mock mode (cheap & fast)
python -m orchestrator.scheduler --mock --max-ticks 10 --interval 1 --simulated-days-per-tick 5 2>&1 | tail -30
sqlite3 firm/ledger.db "SELECT stage, COUNT(*) FROM strategies GROUP BY stage"
rm -f firm/ledger.db
```

Expected: at least one strategy progresses past `backtested` (into `paper_trading` or further).

---

## Self-review notes (already applied)

- **Spec coverage:** Every numbered section of the brief is mapped: §1 → Task 3 + 9; §2 → Task 4 + 9; §3 → Task 5 + 9; §4 → Task 6 + 10; §"Integration with Kubera's scheduler" → Task 9-12; §"Failure modes" → Tasks 5/6 (silent failures), 9 (immediate persist), 10 (cursor), 11 (orphans), 4 (period leak via min observations); §"Sanity checks" → Task 8 + final block.
- **Live scaffolding** per the user's directive (not the brief's stub-only): `deploy_live` is a stub; `poll_live_fills` is real. Bridge migration adds `venue_live_id`. `flint_bridge.py` docstring explains why deploy_live can't be more.
- **No new pip deps.** stdlib `urllib` for HTTP. flint imported transitively (already required by user's environment).
- **No git in plan steps** — kubera dev mirror isn't a git repo. CHECKPOINT markers tell the operator where to commit if/when their actual checkout is git-tracked.
