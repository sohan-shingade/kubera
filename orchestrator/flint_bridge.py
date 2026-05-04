"""Kubera ↔ Flint integration bridge — Phase A-4 lean.

Reads researcher-submitted Flint Strategy classes, runs them through
Flint's backtest + paper-trading engines, and surfaces fills back into
Kubera's ledger. Live deployment is scaffolded only — see deploy_live().

History: Phases 0-3 used a template-classifier ("classify_formula" → render
one of seven hardcoded Strategy templates). That layer caused a class of
"render mismatch" bugs (RUNBOOK §9.10) where the template silently
implemented a different mechanic than the researcher intended. Phase A-4
(2026-04-21) deletes the entire template path; researchers now submit
Flint Strategy code directly via `submit_signal(strategy_py_content=...)`.
The previous template implementation is preserved at
`orchestrator/flint_bridge.py.preA4` for one-cycle reference.

Data architecture (Flint convention):
- Pyth is the canonical source of truth for all PRICES (OHLC candles for
  SOL/BTC/ETH/etc.), regardless of which venue the strategy trades on.
- Per-venue providers (Hyperliquid/Drift/CCXT) cover venue-specific data:
  funding rates, volume, orderbook snapshots.
- Live execution venue ≠ price source. A `universe` of "SOL-PERP on Drift"
  means Drift is the trade venue; Pyth is still the price source.

Public API (post Phase A-4):
    apply_flint_migrations(ledger_path)             # idempotent ledger ALTERs
    run_backtest(strategy_path, config)             # snapshot-copy DuckDB read; runs backtest
    start_paper(strategy_path, config)              # POSTs to flint serve
    poll_paper_fills(venue_paper_id, since)         # reads paper_trades from DuckDB
    poll_live_fills(venue_live_id, since)           # same for live (when live exists)
    list_flint_paper_session_ids(api_base=...)      # orphan reconciliation
    stop_flint_paper(session_id, ...)               # graceful or kill stop
    deploy_live(strategy_path, config)              # raises NotImplementedError; future

Implementation notes:
- Backtest path uses in-process flint imports; snapshot-copies the DuckDB
  store to a tmp file (RUNBOOK §9.11 — flint serve holds the live file lock).
- Paper start uses HTTP (flint serve must be running); paper polling reads
  the snapshot DB directly.
- Live trading: Flint exposes execution primitives (LiveDriftContext etc.)
  but no LiveTradingEngine analog of PaperTradingEngine. A standalone
  `live_executor_<desk>` service is the planned shape; not built yet.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Migrations
# ---------------------------------------------------------------------------

def apply_flint_migrations(ledger_path: Path) -> None:
    """Add bridge-specific columns to ledger tables. Idempotent.

    strategies:
      venue_paper_id        TEXT  — Flint paper session_id.
      venue_live_id         TEXT  — Reserved for live deployment.
      last_paper_poll_ts    TEXT  — ISO timestamp of last fill seen
                                    (NOT poll wall-clock; brief §"Failure
                                    modes": fill duplication).
    paper_fills:
      is_mock               INTEGER  — 1 if written by mock_tick_paper_trading
                                        (random-walk synth), 0 if from
                                        _real_tick_paper_trading (Flint fills).
                                        Dashboards/aggregates should filter on
                                        this to avoid contaminating real P&L
                                        with mock-mode noise (RUNBOOK §9.3).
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

        fill_cols = {row[1] for row in conn.execute("PRAGMA table_info(paper_fills)")}
        if "is_mock" not in fill_cols:
            # DEFAULT 1 for existing rows: older paper_fills were all mock-mode
            # random walks. New rows from either path set it explicitly.
            conn.execute("ALTER TABLE paper_fills ADD COLUMN is_mock INTEGER NOT NULL DEFAULT 1")
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# run_backtest
# ---------------------------------------------------------------------------

# Default fee + slippage assumptions — overridable via config dict.
_DEFAULT_FEE_RATE = 0.0005       # 5 bps — conservative perp taker fee (Drift 5bps, Hyperliquid 2-4bps)
_DEFAULT_SLIPPAGE_MODEL = "FillPipeline (latency + impact + partial)"
_MIN_OOS_OBSERVATIONS = 60       # Kubera strategy.schema.json hard floor


def _parse_market_from_universe(universe: str) -> str:
    """Extract the first XXX-PERP from a universe specification.

    Examples:
      "SOL-PERP, ETH-PERP on Drift" -> "SOL-PERP"
      "SOL-PERP on Drift"           -> "SOL-PERP"

    Raises ValueError if no market found.
    """
    m = re.search(r"\b([A-Z0-9]+-PERP)\b", universe or "")
    if not m:
        raise ValueError(f"Could not parse a XXX-PERP market from universe={universe!r}")
    return m.group(1)


def _parse_markets_from_universe(universe: str) -> list[str]:
    """Extract ALL XXX-PERP markets from a universe specification, in order.

    Examples:
      "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid" -> ["SOL-PERP", "BTC-PERP", "ETH-PERP"]
      "SOL-PERP on Drift"                           -> ["SOL-PERP"]

    Deduplicates while preserving order. Raises ValueError if no market found.
    """
    matches = re.findall(r"\b([A-Z0-9]+-PERP)\b", universe or "")
    if not matches:
        raise ValueError(f"Could not parse any XXX-PERP market from universe={universe!r}")
    seen: set[str] = set()
    out: list[str] = []
    for m in matches:
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


def _date_to_ts(date_str: str) -> int:
    return int(datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


# Pyth Benchmarks API caps each response at 365 days. Chunk requests above this.
_PYTH_MAX_WINDOW_S = 365 * 86400


def _read_candles(conn: Any, market: str, resolution_s: int,
                  start_ts: int, end_ts: int) -> list:
    """Read candles for (market, resolution) in [start_ts, end_ts] from a
    read-only DuckDB connection. No download fallback — see run_backtest
    docstring for the rationale.

    Returns `List[Candle]` ordered by ts ascending. Empty list if the range
    has no data (caller must surface that as a pre-cache error, typically
    via the _MIN_OOS_OBSERVATIONS gate).
    """
    from flint.models import Candle
    rows = conn.execute(
        "SELECT market, resolution_s, ts, open, high, low, close, volume, venue "
        "FROM candles WHERE market = ? AND resolution_s = ? AND ts >= ? AND ts <= ? "
        "ORDER BY ts",
        [market, resolution_s, start_ts, end_ts],
    ).fetchall()
    return [
        Candle(
            market=r[0], resolution_s=int(r[1]), ts=int(r[2]),
            open=float(r[3]), high=float(r[4]), low=float(r[5]),
            close=float(r[6]), volume=float(r[7]),
            venue=(r[8] or "pyth"),
        )
        for r in rows
    ]


def _read_funding_rates(conn: Any, venue: str, market: str,
                         start_ts: int, end_ts: int) -> list:
    """Read venue-specific funding rates from a read-only DuckDB connection.

    Returns `List[FundingRate]` that BacktestEngine understands. Empty list
    if no coverage in the window — engine silently applies no funding, which
    is the honest outcome.
    """
    from flint.models import FundingRate
    rows = conn.execute(
        "SELECT venue, market, ts, rate_hourly, mark_price, index_price "
        "FROM venue_funding_rates WHERE venue = ? AND market = ? AND ts >= ? AND ts <= ? "
        "ORDER BY ts",
        [venue, market, start_ts, end_ts],
    ).fetchall()
    return [
        FundingRate(
            market=r[1], ts=int(r[2]), rate=float(r[3]),
            oracle_price=float(r[5] or 0.0),
            mark_price=float(r[4] or 0.0),
            source=r[0],
        )
        for r in rows
    ]


def run_backtest(strategy_path: Path, config: dict) -> dict:
    """Run a Flint backtest on the given strategy file and return Kubera-shaped metrics.

    Required config keys:
      start_date (YYYY-MM-DD), end_date (YYYY-MM-DD), initial_capital (float), universe (str)
    Optional:
      store_path (str)         -- override Flint DuckDB location (default: ./data/flint.duckdb)
      resolution_s (int)       -- candle width (default 3600 = 1h)
      fee_rate (float)         -- default 0.0005 (5 bps)
      slippage_model (str)     -- recorded in output (default FillPipeline description)
      raw_output_dir (str)     -- where to drop the raw_flint_output_path JSON (default: tempfile)

    Returns a dict matching FLINT_INTEGRATION_BRIEF.md section 2 exactly.

    Raises:
      ValueError if config is missing required keys, market unparseable,
        or the requested OOS window has < 60 observations.
      RuntimeError if Flint's BacktestEngine raises.
    """
    # ---- 1. Type + config sanity ----
    if not isinstance(strategy_path, Path):
        raise ValueError(f"strategy_path must be a pathlib.Path, got {type(strategy_path).__name__}")
    if not strategy_path.exists():
        raise ValueError(f"strategy_path does not exist: {strategy_path}")
    if not isinstance(config, dict):
        raise ValueError(f"config must be a dict, got {type(config).__name__}")
    try:
        start_date = config["start_date"]
        end_date = config["end_date"]
        initial_capital_raw = config["initial_capital"]
        universe = config["universe"]
    except KeyError as e:
        raise ValueError(
            f"config missing required key: {e}. "
            f"Required: start_date (YYYY-MM-DD str), end_date (YYYY-MM-DD str), "
            f"initial_capital (number), universe (str like 'SOL-PERP on Drift')."
        ) from e
    if not isinstance(universe, str):
        raise ValueError(
            f"config['universe'] must be a string like 'SOL-PERP' or 'SOL-PERP on Drift', "
            f"got {type(universe).__name__}: {universe!r}. "
            f"If you have a list of markets, pass the first one as a string."
        )
    if not isinstance(start_date, str) or not isinstance(end_date, str):
        raise ValueError(
            f"config['start_date'] and config['end_date'] must be YYYY-MM-DD strings; "
            f"got start_date={type(start_date).__name__}, end_date={type(end_date).__name__}"
        )
    try:
        initial_capital = float(initial_capital_raw)
    except (TypeError, ValueError) as e:
        raise ValueError(
            f"config['initial_capital'] must be a number, got {initial_capital_raw!r}"
        ) from e
    if initial_capital <= 0:
        raise ValueError(f"config['initial_capital'] must be positive, got {initial_capital}")
    try:
        start_ts = _date_to_ts(start_date)
        end_ts = _date_to_ts(end_date)
    except ValueError as e:
        raise ValueError(f"Invalid date format (expected YYYY-MM-DD): {e}") from e
    if end_ts <= start_ts:
        raise ValueError(f"end_date ({end_date}) must be after start_date ({start_date})")

    # Phase 3 Blocker 3: universe may list multiple markets for cross-sectional
    # strategies (e.g. "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid"). If so we
    # pass BacktestEngine.run() a Dict[str, List[Candle]] and concatenate
    # funding across markets; the engine picks the longest stream as primary
    # and exposes the rest via ctx.set_market_histories per bar.
    markets = _parse_markets_from_universe(universe)
    primary_market = markets[0]
    resolution_s = int(config.get("resolution_s", 3600))
    fee_rate = float(config.get("fee_rate", _DEFAULT_FEE_RATE))
    slippage_model = config.get("slippage_model", _DEFAULT_SLIPPAGE_MODEL)

    # ---- 2. Load candles (per market) + funding (concatenated) ----
    # DuckDB takes an EXCLUSIVE file lock even for read_only=True opens, so
    # we cannot coexist with `flint serve` (which holds a writer on the same
    # file) by simply passing `read_only=True`. The portable fix is to
    # snapshot-copy the DB + its WAL to a tmp file and read from there.
    # Cost: one ~16MB file copy per backtest; Phase 3 does 1-3 per hour so
    # this is negligible. Consequence: no download-on-miss fallback — data
    # must be pre-cached via scripts/download_*.py. A miss surfaces as the
    # _MIN_OOS_OBSERVATIONS error below, which is the intended loud failure.
    import duckdb
    import os as _os
    import shutil as _shutil
    import tempfile as _tempfile
    store_path = config.get("store_path", "./data/flint.duckdb")
    funding_venue = config.get("funding_venue", "hyperliquid")
    candles_by_market: dict[str, list] = {}
    funding_rates_list: list | None = None

    if not _os.path.exists(store_path):
        raise RuntimeError(
            f"Flint store not found at {store_path}. Pre-cache required — run "
            f"scripts/download_sol_perp_pyth.py and scripts/download_funding_hyperliquid.py."
        )
    # Snapshot to a process-exclusive tmp DB so concurrent `flint serve` stays untouched.
    _snap_fd, _snap_path = _tempfile.mkstemp(suffix=".duckdb", prefix="flint_bt_snap_")
    _os.close(_snap_fd)
    _snap_wal = _snap_path + ".wal"
    try:
        _shutil.copy2(store_path, _snap_path)
        # Include WAL if present — otherwise we'd miss recently-committed rows
        # that DuckDB holds in the write-ahead log until the next checkpoint.
        _src_wal = store_path + ".wal"
        if _os.path.exists(_src_wal):
            _shutil.copy2(_src_wal, _snap_wal)

        conn = duckdb.connect(_snap_path)
        try:
            for m in markets:
                candles_by_market[m] = _read_candles(conn, m, resolution_s, start_ts, end_ts)
            if config.get("include_funding", False):
                funding_rates_list = []
                for m in markets:
                    funding_rates_list.extend(
                        _read_funding_rates(conn, funding_venue, m, start_ts, end_ts)
                    )
        finally:
            conn.close()
    finally:
        for _p in (_snap_path, _snap_wal):
            try:
                if _os.path.exists(_p):
                    _os.unlink(_p)
            except Exception:
                pass

    # The OOS-observations floor applies to the primary market's candle stream.
    # Secondary markets with less coverage don't fail the backtest — the engine
    # just exposes a shorter history to the strategy when asked.
    primary_candles = candles_by_market[primary_market]
    if len(primary_candles) < _MIN_OOS_OBSERVATIONS:
        raise ValueError(
            f"OOS window too short: got {len(primary_candles)} candles in [{config['start_date']}, "
            f"{config['end_date']}] for {primary_market}@{resolution_s}s; need "
            f">={_MIN_OOS_OBSERVATIONS} to satisfy strategy.schema.json oos_observations."
        )

    # ---- 3. Load strategy + run backtest ----
    from flint.strategy.loader import load_user_strategy
    strategy = load_user_strategy(strategy_path.read_text())

    from flint.backtest.engine import BacktestEngine
    from flint.analytics.metrics import compute_metrics
    engine = BacktestEngine(strategy, initial_capital=initial_capital, fee_rate=fee_rate,
                            funding_rates=funding_rates_list)
    # Single-market: pass a plain list for backwards compat with the v1 engine
    # code path. Multi-market: pass the dict and let the engine split primary
    # vs. extra internally.
    if len(markets) == 1:
        bt_result = engine.run(primary_candles)
    else:
        bt_result = engine.run(candles_by_market)
    metrics = compute_metrics(bt_result, initial_capital=initial_capital,
                              periods_per_year=365.25 * 24 * 3600 / resolution_s)

    # Phase A bug-loop (2026-04-22): Flint computes Sharpe with rf=0
    # (Information Ratio convention). For honest cross-strategy comparison —
    # especially before promoting to paper / live — we need a rf-adjusted
    # Sharpe so a strategy that just "earned T-bill yield via long beta"
    # doesn't look like alpha. Default rf = 5% (3-month US T-bill).
    # Set risk_free_rate_annual=0.0 in config for the IR-only convention.
    rf_annual = float(config.get("risk_free_rate_annual", 0.05))
    raw_ir = float(bt_result.sharpe_ratio)  # Flint's IR (rf=0)
    ann_vol_pct = float(metrics.annualized_volatility_pct)
    if ann_vol_pct > 1e-9:
        # annualized_volatility_pct is in PERCENT; convert to decimal for the math
        rf_adjusted_sharpe = raw_ir - (rf_annual / (ann_vol_pct / 100.0))
    else:
        # Zero-vol portfolio (no trades, or constant equity): rf adjustment
        # is undefined; report Flint's value (which is 0 in degenerate cases).
        rf_adjusted_sharpe = raw_ir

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

    # ---- 5. Normalize to Kubera shape (brief section 2 verbatim) ----
    period_start = datetime.fromtimestamp(primary_candles[0].ts, tz=timezone.utc).strftime("%Y-%m-%d")
    period_end = datetime.fromtimestamp(primary_candles[-1].ts, tz=timezone.utc).strftime("%Y-%m-%d")

    return {
        "oos_sharpe": float(rf_adjusted_sharpe),
        # Phase A bug-loop: oos_sharpe is now rf-adjusted (default rf=5%).
        # The original Flint Information Ratio (rf=0) is preserved here so
        # the reviewer can audit the adjustment without re-running.
        "oos_sharpe_gross": raw_ir,
        "risk_free_rate_annual": rf_annual,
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


# ---------------------------------------------------------------------------
# Walk-forward
# ---------------------------------------------------------------------------

def run_walk_forward(strategy_path: Path, config: dict, n_folds: int = 5) -> dict:
    """Real walk-forward analysis: divide [start_date, end_date] into N
    equal-time slices, run backtest on each, return per-fold + aggregate
    metrics. Replaces the oos_sharpe × 0.5 PROXY (RUNBOOK §9.7).

    Why this matters (2026-04-22 finding): single-window Tech backtests on
    the post-cutoff 3-month slice were giving deeply negative Sharpe
    estimates that turned out to be mostly a regime-change effect, not
    statements about strategy quality. The 5-fold spread reveals whether
    a strategy's edge is robust across regimes (consistent positive folds)
    or just one lucky window (one big fold, others zero).

    Args:
      strategy_path: same as run_backtest
      config:        same as run_backtest. start_date / end_date define
                     the FULL span that gets sliced. Each fold inherits
                     the same fee_model / risk_free_rate_annual / etc.
      n_folds:       number of equal-time slices (default 5)

    Returns:
      {
        "folds": [{"start": "...", "end": "...", "sharpe": <rf-adj>,
                    "trades_count": int, "max_drawdown_pct": float}, ...],
        "median_sharpe": float,        # promotion gate uses this
        "min_sharpe": float,           # regime-stability gate
        "mean_sharpe": float,
        "n_folds": int,
        "windows_with_zero_trades": int,
      }

    A fold with zero trades is treated as Sharpe=0 (not None) — this is
    the conservative choice for the promotion gate (median across folds).
    Strategies that never fire in some regimes look worse, which is
    correct (you can't deploy a strategy that doesn't trade).
    """
    if n_folds < 2:
        raise ValueError(f"n_folds must be >= 2, got {n_folds}")
    if "start_date" not in config or "end_date" not in config:
        raise ValueError("config must include start_date and end_date for walk-forward")

    start_ts = _date_to_ts(config["start_date"])
    end_ts = _date_to_ts(config["end_date"])
    if end_ts <= start_ts:
        raise ValueError(f"end_date must be after start_date for walk-forward")

    span_s = end_ts - start_ts
    fold_s = span_s // n_folds

    folds_out = []
    sharpes_for_agg = []
    zero_trade_folds = 0

    for k in range(n_folds):
        fs = start_ts + k * fold_s
        fe = start_ts + (k + 1) * fold_s if k < n_folds - 1 else end_ts
        fold_config = dict(config)
        fold_config["start_date"] = datetime.fromtimestamp(fs, tz=timezone.utc).strftime("%Y-%m-%d")
        fold_config["end_date"] = datetime.fromtimestamp(fe, tz=timezone.utc).strftime("%Y-%m-%d")
        # Each fold writes to its own raw subdir so we don't collide.
        fold_config["raw_output_dir"] = str(Path(config.get("raw_output_dir", "/tmp")) / f"wf_fold_{k}")

        try:
            r = run_backtest(strategy_path, fold_config)
            sh = float(r.get("oos_sharpe") or 0.0)
            tc = int(r.get("trades_count") or 0)
            dd = float(r.get("max_drawdown_pct") or 0.0)
        except Exception as e:
            # A fold can fail (insufficient bars, etc.). Treat as Sharpe=0,
            # don't break the run; surface the error in the fold record.
            sh, tc, dd = 0.0, 0, 0.0
            folds_out.append({
                "start": fold_config["start_date"], "end": fold_config["end_date"],
                "sharpe": 0.0, "trades_count": 0, "max_drawdown_pct": 0.0,
                "error": f"{type(e).__name__}: {e}",
            })
            sharpes_for_agg.append(0.0)
            zero_trade_folds += 1
            continue

        if tc == 0:
            zero_trade_folds += 1
        folds_out.append({
            "start": fold_config["start_date"], "end": fold_config["end_date"],
            "sharpe": sh, "trades_count": tc, "max_drawdown_pct": dd,
        })
        sharpes_for_agg.append(sh)

    sorted_sh = sorted(sharpes_for_agg)
    n = len(sorted_sh)
    median = sorted_sh[n // 2] if n % 2 == 1 else 0.5 * (sorted_sh[n // 2 - 1] + sorted_sh[n // 2])
    return {
        "folds": folds_out,
        "median_sharpe": float(median),
        "min_sharpe": float(min(sharpes_for_agg)) if sharpes_for_agg else 0.0,
        "mean_sharpe": float(sum(sharpes_for_agg) / len(sharpes_for_agg)) if sharpes_for_agg else 0.0,
        "n_folds": n_folds,
        "windows_with_zero_trades": zero_trade_folds,
    }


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
    if not isinstance(strategy_path, Path):
        raise ValueError(f"strategy_path must be a pathlib.Path, got {type(strategy_path).__name__}")
    if not strategy_path.exists():
        raise ValueError(f"strategy_path does not exist: {strategy_path}")
    if not isinstance(config, dict):
        raise ValueError(f"config must be a dict, got {type(config).__name__}")
    try:
        initial_capital = float(config["initial_capital"])
        max_position_size = float(config["max_position_size"])
        venues = config["venues"]
        kill_switch_pct = float(config["kill_switch_pct"])
        market = config["market"]
    except KeyError as e:
        raise ValueError(
            f"config missing required key: {e}. "
            f"Required: initial_capital (number), max_position_size (0-1), "
            f"venues (list[str] with exactly one entry), kill_switch_pct (0-1), market (str)."
        ) from e
    except (TypeError, ValueError) as e:
        raise ValueError(f"config has wrong-typed value: {e}") from e

    if not isinstance(venues, list) or len(venues) != 1:
        raise ValueError(f"start_paper supports exactly one venue per session; got venues={venues!r}")
    if not isinstance(venues[0], str):
        raise ValueError(f"venues[0] must be a string, got {type(venues[0]).__name__}")
    if not isinstance(market, str) or not market.strip():
        raise ValueError(f"config['market'] must be a non-empty string, got {market!r}")
    if not (0.0 < kill_switch_pct <= 1.0):
        raise ValueError(f"kill_switch_pct must be in (0, 1], got {kill_switch_pct}")
    if not (0.0 < max_position_size <= 1.0):
        raise ValueError(f"max_position_size must be in (0, 1], got {max_position_size}")
    if initial_capital <= 0:
        raise ValueError(f"initial_capital must be positive, got {initial_capital}")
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


def list_flint_paper_session_ids(api_base: str = _DEFAULT_FLINT_API_BASE) -> Optional[set[str]]:
    """List all paper session_ids Flint currently knows about.

    Used by the scheduler at startup to detect orphans (Flint sessions with no
    matching venue_paper_id in the Kubera ledger).

    Returns:
      set[str] — session_ids currently tracked by Flint (possibly empty).
      None    — Flint was unreachable. Caller should not treat this as "no
                orphans to reconcile" — it's "we don't know yet."
    """
    try:
        response = _http_get_json(f"{api_base}/api/v1/paper/sessions")
    except RuntimeError:
        return None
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


_DEFAULT_FLINT_STORE_PATH = "./data/flint.duckdb"


def poll_paper_fills(
    venue_paper_id: str,
    since: datetime,
    *,
    api_base: Optional[str] = None,
    store_path: str = _DEFAULT_FLINT_STORE_PATH,
) -> list[dict]:
    """Return Kubera-shaped fills closed strictly after `since`.

    Two paths:
      - HTTP (preferred when `api_base` is set): GET /api/v1/paper/trades/{sid}.
        This is the only safe path when `flint serve` is running, because
        Flint holds an exclusive DuckDB write lock on flint.duckdb and
        opening it from a second process throws
        `IO Error: Could not set lock on file ...`. The lock-conflict bug
        silently broke every paper-fill poll until this argument existed.
      - Direct DB read (fallback when `api_base is None`): opens the store
        via FlintStore. Used by unit tests with a fresh tmp_path DB. Only
        safe when no other process holds the file.

    Each Flint trade row represents a closed round-trip; we map the closing
    fill (exit_price, exit_ts) into a Kubera paper_fills row.

    Includes ALL closed trades. Flint v1.5.x routes paper trades through
    replay-forward execution (`PaperTradingEngine.deploy_session`) so every
    trade arrives with is_replay=True. We treat replay+live alike — both
    are real paper fills as far as kubera promotion logic is concerned.

    Returns [] when no new trades — not an error.

    Caller MUST persist max(filled_at) from the returned list back to its
    "last polled" cursor. Using `datetime.now()` as the next `since` will lose
    fills that arrived between the previous poll and now.
    """
    if since.tzinfo is None:
        # Defensive: Kubera stores ISO timestamps with 'Z'; fromisoformat may
        # return naive. Treat naive as UTC.
        since = since.replace(tzinfo=timezone.utc)
    since_ts = int(since.timestamp())

    if api_base is not None:
        url = f"{api_base.rstrip('/')}/api/v1/paper/trades/{venue_paper_id}"
        response = _http_get_json(url)
        all_trades = response.get("trades", []) or []
    else:
        from flint.store import FlintStore
        from flint.paper.session_store import PaperSessionStore

        store = FlintStore(store_path)
        try:
            ss = PaperSessionStore(store)
            all_trades = ss.get_trades(venue_paper_id)
        finally:
            store.close()

    out: list[dict] = []
    for t in all_trades:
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
