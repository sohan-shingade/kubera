"""research.preflight — pre-flight sanity check (KUBERA_V2_DESIGN.md §3b Fix 1).

Cheap, deterministic checks that catch obviously-bad strategies BEFORE wasting
a full gauntlet backtest. Budget < 1s. Run synchronously inside the
`submit_strategy` tool (research.submit); a failure returns a structured result
so the researcher fixes and resubmits in-session.

The six checks (§3b Fix 1 table), in order:

  1. compiles            — code parses, passes the AST denylist, runs in the
                           empty-env sandbox without error
  2. signal_non_constant — the signal is not the same value on every bar
  3. signal_range        — every signal value is finite (no NaN / inf) and
                           within a sane bound (|w| <= MAX_ABS_WEIGHT)
  4. data_tables         — declared data tables all exist in the catalog
  5. prelim_sharpe       — a quick backtest on a deterministic fixture clears
                           PRELIM_SHARPE_MIN (threshold from launch_config,
                           never a hardcoded constant)
  6. forbidden_direction — no exact theme/market + keyword overlap against
                           forbidden_directions (embeddings deferred — D5)

Cost math is REUSED from gauntlet/ (engine.run_backtest + costs.resolve_fee_bps)
— this module never re-implements a backtest or a cost model.
"""
from __future__ import annotations

import math
import sqlite3

import numpy as np
import pandas as pd

from gauntlet import costs, engine
from research import sandbox

# Sane signal bound: a portfolio weight beyond this is structurally unbounded.
MAX_ABS_WEIGHT = 10.0

# Catalog tables a strategy may legitimately declare it reads. The market-data
# tables live in firm/market_data.db (candles, funding); the strategy itself
# only ever sees arrays passed IN, so this is a declaration sanity check.
_CATALOG_TABLES = frozenset({"candles", "funding", "listings", "data_catalog"})

# Words too generic to count as a forbidden-direction keyword overlap.
_STOPWORDS = frozenset(
    {"the", "a", "an", "on", "of", "in", "and", "or", "to", "for", "with",
     "simple", "strategy", "signal", "trade", "trading", "hourly", "daily"}
)

# Default preliminary Sharpe floor (§3b Fix 1: "Preliminary Sharpe > 0.3").
# Stored in launch_config so it is operator-tunable, not a hardcoded constant.
_PRELIM_SHARPE_KEY = "preflight_prelim_sharpe_min"
_PRELIM_SHARPE_DEFAULT = 0.3


def _failed(check: str, detail: str) -> dict:
    return {"preflight": "failed", "check": check, "detail": detail}


def _resolve_prelim_sharpe_min(conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT value FROM launch_config WHERE config_key = ?",
        (_PRELIM_SHARPE_KEY,),
    ).fetchone()
    if row is None or row[0] is None:
        return _PRELIM_SHARPE_DEFAULT
    try:
        return float(row[0])
    except (TypeError, ValueError):
        return _PRELIM_SHARPE_DEFAULT


def _fixture_closes(n: int = 240) -> list[float]:
    """Deterministic trending fixture with mean-reverting noise, so a
    momentum-aligned signal earns a positive Sharpe and an anti-momentum one
    earns a negative Sharpe. No I/O — the quick backtest must be <1s and must
    not touch firm/market_data.db read-write."""
    rng = np.random.default_rng(1234)
    drift = 0.0008
    noise = rng.normal(0.0, 0.004, size=n)
    rets = drift + noise
    prices = 100.0 * np.cumprod(1.0 + rets)
    return [float(p) for p in prices]


def _quick_sharpe(
    conn: sqlite3.Connection,
    signal: list[float],
    closes: list[float],
    execution_style: str,
) -> float:
    """Quick backtest Sharpe via the SHARED gauntlet engine + cost model.

    The signal is a per-bar weight on a single synthetic coin; fees come from
    fee_schedule (resolve_fee_bps), never a constant.
    """
    idx = list(range(len(closes)))
    closes_df = pd.DataFrame({"SYN": closes}, index=idx)
    positions = pd.DataFrame({"SYN": signal}, index=idx)
    fee_bps = costs.resolve_fee_bps(conn, execution_style=execution_style)
    res = engine.run_backtest(positions, closes_df, fee_bps=fee_bps)
    return res.sharpe


def _keywords(text: str) -> set[str]:
    toks = "".join(c.lower() if c.isalnum() else " " for c in text).split()
    return {t for t in toks if t not in _STOPWORDS and len(t) > 2}


def _forbidden_match(conn: sqlite3.Connection, declared_meta: dict) -> str | None:
    """Exact theme/market match + keyword overlap vs forbidden_directions
    (§3b Fix 1; embeddings deferred — D5). Returns the matching description, or
    None. A match is: keyword overlap with the forbidden description AND either
    the theme or the market token appearing in that description."""
    theme = str(declared_meta.get("theme", ""))
    market = str(declared_meta.get("market", ""))
    cand_kw = _keywords(theme) | _keywords(market)
    if not cand_kw:
        return None
    rows = conn.execute(
        "SELECT description FROM forbidden_directions WHERE status = 'forbidden'"
    ).fetchall()
    for row in rows:
        desc = row[0] or ""
        desc_kw = _keywords(desc)
        overlap = cand_kw & desc_kw
        exact = (theme and theme.lower() in desc.lower()) or (
            market and market.lower() in desc.lower())
        # require both an exact theme/market token presence AND keyword overlap
        if overlap and (exact or len(overlap) >= 2):
            return desc
    return None


def run_preflight(
    conn: sqlite3.Connection,
    strategy_code: str,
    declared_meta: dict,
) -> dict:
    """Run the six §3b Fix 1 checks. Returns {"preflight":"passed", ...} or a
    structured failure {"preflight":"failed","check":...,"detail":...}.

    declared_meta carries: theme, market, coins, execution_style, data_tables.
    """
    import tempfile

    execution_style = declared_meta.get("execution_style", "taker")

    # --- Check 1: compiles + AST denylist + runs in the empty-env sandbox ---
    with tempfile.TemporaryDirectory(prefix="preflight_") as scratch:
        try:
            sandbox.check_ast(strategy_code, scratch_dir=scratch)
        except SyntaxError as exc:
            return _failed("compiles", f"syntax error: {exc}")
        except sandbox.SandboxViolation as exc:
            # A parse failure surfaces as 'compiles'; a real denylist hit as
            # 'sandbox'.
            msg = str(exc)
            if "does not parse" in msg:
                return _failed("compiles", msg)
            return _failed("sandbox", msg)

        closes = _fixture_closes()
        market_data = {"BTC": closes, "SYN": closes}
        try:
            run = sandbox.run_in_sandbox(strategy_code, market_data, scratch)
        except Exception as exc:  # noqa: BLE001 — subprocess/timeout failure
            return _failed("compiles", f"sandbox execution failed: {exc}")
        if "error" in run:
            return _failed("compiles", run["error"])
        signal = run.get("signal")
        if not signal or len(signal) != len(closes):
            return _failed(
                "compiles",
                f"signal length {len(signal) if signal else 0} != "
                f"{len(closes)} bars")

    # --- Check 2: signal non-constant ---
    if len(set(signal)) <= 1:
        return _failed(
            "signal_non_constant",
            "strategy outputs the same value for every bar")

    # --- Check 3: signal range finite / bounded ---
    for v in signal:
        if not math.isfinite(v):
            return _failed("signal_range", f"non-finite signal value: {v}")
        if abs(v) > MAX_ABS_WEIGHT:
            return _failed(
                "signal_range",
                f"signal weight {v} exceeds |{MAX_ABS_WEIGHT}| bound")

    # --- Check 4: declared data tables exist in the catalog ---
    declared_tables = declared_meta.get("data_tables", []) or []
    unknown = [t for t in declared_tables if t not in _CATALOG_TABLES]
    if unknown:
        return _failed(
            "data_tables",
            f"strategy declares unknown data table(s): {unknown}")

    # --- Check 5: preliminary Sharpe > threshold (quick backtest) ---
    sharpe_min = _resolve_prelim_sharpe_min(conn)
    sharpe = _quick_sharpe(conn, signal, closes, execution_style)
    if not math.isfinite(sharpe) or sharpe <= sharpe_min:
        return _failed(
            "prelim_sharpe",
            f"preliminary Sharpe {sharpe:.3f} <= {sharpe_min:.3f} threshold")

    # --- Check 6: no forbidden-direction match ---
    match = _forbidden_match(conn, declared_meta)
    if match is not None:
        return _failed(
            "forbidden_direction",
            f"matches a forbidden direction: {match!r}")

    return {"preflight": "passed", "prelim_sharpe": sharpe}
