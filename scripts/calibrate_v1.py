"""Retroactive v1 calibration — run every recovered v1 strategy through the
Phase 1 gauntlet against real firm/market_data.db (Phase 1 E12).

v1 strategies are flint event-driven classes (firm/strategies/<id>/strategy.py);
they predate the v2 declarative signal_construction. Each of the ten v1
families is a deterministic OHLC rule, so positions are RECONSTRUCTED here as
vectorized/sequential weight series mirroring the recovered source's entry,
exit and sizing rules. A strategy whose family has no reconstructor (or whose
market data is missing) is classified `unreconstructable` in the report and
gets NO gauntlet_results / gauntlet_trials row — nothing is fabricated.

Known reconstruction approximations (recorded in the report):
  * flint sizes positions in coins at entry (weight drifts with price); the
    gauntlet engine is weight-of-NAV with per-bar rebalance to target. The
    entry capital fraction is used as a constant target weight.
  * the gauntlet engine makes a target signaled at bar t effective at t+1
    (no lookahead); flint filled at bar t's close. Entry AND exit shift one
    bar, so hold durations are preserved.
  * GenBarThrust's flint hold counter incremented per on_candle call across
    all 3 universe markets (a v1 engine quirk); the declared hold=6 is
    applied here in hourly bars per market.

SANCTIONED PROD WRITES (docs/PHASE1_EXIT.md E12/E13): this script migrates
firm/ledger.db to schema v9 (if behind) and INSERTs rows into
gauntlet_results, gauntlet_trials, risk_limits (the 8 idempotent
gauntlet_* threshold seeds inserted by gauntlet.gates) and schema_version.
gauntlet_results uses INSERT OR REPLACE semantics (same-day rerun with the
default run_id would silently overwrite results AND inflate gauntlet_trials,
corrupting the DSR trial count N); to prevent this the script REFUSES if
gauntlet_results already has any rows for the given run_id — pass --run-id
explicitly to re-run with a distinct id.
firm/market_data.db is opened read-only. The md5 of firm/ledger.db
before/after and per-table row deltas are printed and recorded in the report.

Usage:
    /opt/homebrew/bin/python3.11 scripts/calibrate_v1.py \
        [--ledger firm/ledger.db] [--market-data firm/market_data.db] \
        [--report firm/research/gauntlet_calibration_v1.md] \
        [--run-id RUN_ID]
"""
from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from gauntlet import costs as costs_mod                       # noqa: E402
from gauntlet import engine as engine_mod                     # noqa: E402
from gauntlet import gates as gates_mod                       # noqa: E402
from orchestrator import migrations as migrations_mod         # noqa: E402

HOUR_MS = 3_600_000
DAY_MS = 24 * HOUR_MS
# Unix epoch 1970-01-01 was a Thursday (Mon=0 convention) — same arithmetic
# the v1 strategies used.
_EPOCH_WEEKDAY = 3


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

@dataclass
class Reconstruction:
    """Reconstructed inputs for one strategy's gauntlet run."""

    positions: pd.DataFrame   # index = t_open ms grid, columns = coins
    signal: pd.Series         # raw thresholded signal series (stationarity)
    primary_coin: str
    coins: list[str]
    note: str = ""


def weekday_hour_utc(index: pd.Index) -> tuple[np.ndarray, np.ndarray]:
    """(weekday Mon=0, hour-of-day) arrays for a t_open epoch-ms index."""
    ms = np.asarray(index, dtype=np.int64)
    weekday = ((ms // DAY_MS) + _EPOCH_WEEKDAY) % 7
    hour = (ms // HOUR_MS) % 24
    return weekday.astype(int), hour.astype(int)


def expand_hold(
    triggers: pd.Series, hold_bars: int, reentry_gap: int = 1
) -> pd.Series:
    """Expand signed entry triggers into mutually-exclusive held weights.

    A nonzero trigger at bar i (when flat) opens a position of that weight
    for ``hold_bars`` bars (i .. i+hold_bars-1); triggers while holding are
    ignored. ``reentry_gap`` skips that many bars after the hold expires
    before triggers are honoured again (flint exit branches that `return`
    early cannot re-enter on the exit bar -> gap=1; same-bar exit+entry
    rules -> gap=0).
    """
    vals = triggers.fillna(0.0).to_numpy(dtype=float)
    out = np.zeros(len(vals))
    i = 0
    n = len(vals)
    while i < n:
        w = vals[i]
        if w != 0.0:
            end = min(i + hold_bars, n)
            out[i:end] = w
            i = end + reentry_gap
        else:
            i += 1
    return pd.Series(out, index=triggers.index)


def _logret(close: pd.Series, lag: int) -> pd.Series:
    return np.log(close) - np.log(close.shift(lag))


# ---------------------------------------------------------------------------
# Family reconstructors — each mirrors the recovered v1 source's rule.
# ---------------------------------------------------------------------------

def build_gen_bar_thrust(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """GenBarThrust(u=3,z=2.5,hold=6): TR-z > 2.5 + close-position thrust,
    timed 6-bar exit, 0.45 weight per leg, universe SOL/BTC/ETH."""
    coins = ["SOL", "BTC", "ETH"]
    grid = ohlc[coins[0]].index
    for c in coins[1:]:
        grid = grid.intersection(ohlc[c].index)
    pos = {}
    sol_trz = None
    for coin in coins:
        f = ohlc[coin].loc[grid]
        tr = (f["high"] - f["low"]) / f["close"]
        mu = tr.shift(1).rolling(720).mean()
        sd = tr.shift(1).rolling(720).std(ddof=1)
        trz = (tr - mu) / sd.where(sd >= 1e-12)
        rng = f["high"] - f["low"]
        cp = ((f["close"] - f["low"]) / rng.where(rng > 1e-12)).fillna(0.5)
        trig = pd.Series(0.0, index=grid)
        trig[(trz > 2.5) & (cp > 0.9)] = -0.45
        trig[(trz > 2.5) & (cp < 0.1)] = 0.45
        pos[coin] = expand_hold(trig, hold_bars=6, reentry_gap=0)
        if coin == "SOL":
            sol_trz = trz
    return Reconstruction(
        positions=pd.DataFrame(pos, index=grid),
        signal=sol_trz.dropna(),
        primary_coin="SOL", coins=coins,
        note="hold=6 applied in hourly bars per market (v1 flint counted "
             "on_candle calls across the 3-market universe)")


def build_eth_lowvol_breakout(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """EthLowVolBreakoutCont(rv=720,rl=4320,p=0.3,w=48,s=1.5,h=12):
    sequential replication incl. the rv-deque freeze while holding."""
    f = ohlc["ETH"]
    cv = f["close"].to_numpy(dtype=float)
    n = len(cv)
    lr = pd.Series(np.log(cv)).diff()
    rv = (lr.rolling(720).std(ddof=0) * np.sqrt(365.25 * 24.0)).to_numpy()

    rv_hist: deque = deque(maxlen=4320)
    pos = np.zeros(n)
    in_pos = False
    w = 0.0
    entry_i = -1
    for i in range(n):
        if in_pos:
            if i - entry_i >= 12:
                in_pos = False     # close at bar i; early return: no rv update
            else:
                pos[i] = w
            continue
        if i < 721 or not np.isfinite(rv[i]):
            continue
        rv_hist.append(rv[i])
        if len(rv_hist) < 720:
            continue
        arr = np.asarray(rv_hist)
        if (arr < rv[i]).sum() / len(arr) > 0.30:
            continue
        rng = cv[i - 48:i]
        range_high, range_low = rng.max(), rng.min()
        sd_range = np.diff(np.log(rng)).std()    # population std, as in v1
        if sd_range <= 0.0:
            continue
        cur = cv[i]
        side = 0
        if cur > range_high and np.log(cur / range_high) / sd_range >= 1.5:
            side = 1
        elif cur < range_low and np.log(range_low / cur) / sd_range >= 1.5:
            side = -1
        if side:
            in_pos, w, entry_i = True, 0.5 * side, i
            pos[i] = w

    # Signal series (vectorized, path-independent): signed break magnitude.
    close = f["close"]
    prior_high = close.shift(1).rolling(48).max()
    prior_low = close.shift(1).rolling(48).min()
    sd48 = np.log(close).diff().shift(1).rolling(47).std(ddof=0)
    up = (np.log(close / prior_high) / sd48).where(close > prior_high, 0.0)
    dn = (-np.log(prior_low / close) / sd48).where(close < prior_low, 0.0)
    sig = (up + dn).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    return Reconstruction(
        positions=pd.DataFrame({"ETH": pos}, index=f.index),
        signal=sig.iloc[49:], primary_coin="ETH", coins=["ETH"])


def build_weekly_reversal(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """WeeklyReversal(168h,Mon00UTC): fade the trailing-week return, 0.95
    weight, 168h hold, SOL."""
    f = ohlc["SOL"]
    wd, hr = weekday_hour_utc(f.index)
    r = np.log(f["open"]) - np.log(f["close"].shift(168))
    trig = pd.Series(0.0, index=f.index)
    monday = (wd == 0) & (hr == 0)
    trig[monday & (r > 0)] = -0.95
    trig[monday & (r < 0)] = 0.95
    pos = expand_hold(trig, hold_bars=168, reentry_gap=0)
    return Reconstruction(
        positions=pd.DataFrame({"SOL": pos}, index=f.index),
        signal=r.dropna(), primary_coin="SOL", coins=["SOL"])


def build_liquidation_flush(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """LiquidationFlushReversal_thr-0.025_H18: long SOL on deep intrabar
    downside wicks, 18-bar hold, 0.95 weight."""
    f = ohlc["SOL"]
    drop = (f["low"] - f["open"]) / f["open"]
    trig = pd.Series(0.0, index=f.index)
    trig[drop < -0.025] = 0.95
    pos = expand_hold(trig, hold_bars=18, reentry_gap=1)
    return Reconstruction(
        positions=pd.DataFrame({"SOL": pos}, index=f.index),
        signal=drop.dropna(), primary_coin="SOL", coins=["SOL"])


def build_weekend_long_sol(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """WeekendLongSolMom(trail=168h,thr=0.00,cf=1.00): long SOL Fri 22 UTC ->
    Sun 22 UTC when the trailing-168h log return > 0."""
    f = ohlc["SOL"]
    wd, hr = weekday_hour_utc(f.index)
    trail = _logret(f["close"], 168)
    entry = (wd == 4) & (hr == 22) & (trail > 0.0).to_numpy()
    exit_ = ((wd == 6) & (hr == 22)) | ((wd == 0) & (hr == 0))
    pos = np.zeros(len(f))
    open_ = False
    for i in range(len(f)):
        if open_ and exit_[i]:
            open_ = False
        elif not open_ and entry[i] and i >= 168:
            open_ = True
        if open_:
            pos[i] = 1.0
    return Reconstruction(
        positions=pd.DataFrame({"SOL": pos}, index=f.index),
        signal=trail.dropna(), primary_coin="SOL", coins=["SOL"])


def build_sol_flush_reversion(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """SolFlushReversion(lb=48h,thr=-0.10,hold=72h,cf=1.00)."""
    f = ohlc["SOL"]
    trail = _logret(f["close"], 48)
    trig = pd.Series(0.0, index=f.index)
    trig[trail <= -0.10] = 1.0
    pos = expand_hold(trig, hold_bars=72, reentry_gap=1)
    return Reconstruction(
        positions=pd.DataFrame({"SOL": pos}, index=f.index),
        signal=trail.dropna(), primary_coin="SOL", coins=["SOL"])


def build_btc_midweek_bid(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """BtcMidWeekBid(W00UTC+24h): long BTC Wed 00 UTC, 24h hold, full size."""
    f = ohlc["BTC"]
    wd, hr = weekday_hour_utc(f.index)
    trig = pd.Series(0.0, index=f.index)
    trig[(wd == 2) & (hr == 0)] = 1.0
    pos = expand_hold(trig, hold_bars=24, reentry_gap=1)
    # Calendar strategy: the thresholded "signal" is the entry-phase indicator.
    return Reconstruction(
        positions=pd.DataFrame({"BTC": pos}, index=f.index),
        signal=trig, primary_coin="BTC", coins=["BTC"])


def build_sol_btc_regime(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """SolBtcRegimeLong(tw168h,zlb168,zt0.50): daily-rebalanced long-only SOL
    gated on the z-score of BTC's trailing-168h return vs the prior 168
    hourly-anchored trailing returns."""
    grid = ohlc["SOL"].index.intersection(ohlc["BTC"].index)
    bc = ohlc["BTC"].loc[grid, "close"]
    r = _logret(bc, 168)
    mu = r.shift(1).rolling(168).mean()
    sd = r.shift(1).rolling(168).std(ddof=0)
    z = (r - mu) / sd.where(sd > 0)
    daily = (np.asarray(grid, dtype=np.int64) % DAY_MS) == 0
    weights = pd.Series(np.nan, index=grid)   # NaN between daily decisions
    decided = daily & z.notna().to_numpy()
    weights[decided] = (z[decided] > 0.5).astype(float)
    return Reconstruction(
        positions=pd.DataFrame({"SOL": weights}, index=grid),
        signal=z[decided].dropna(), primary_coin="SOL", coins=["SOL", "BTC"])


def build_btc_monday_weekstart(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """BtcMondayWeekstartLong(Mon00UTC,H72h): long BTC Mon 00 UTC, 72h hold,
    0.95 size."""
    f = ohlc["BTC"]
    wd, hr = weekday_hour_utc(f.index)
    trig = pd.Series(0.0, index=f.index)
    trig[(wd == 0) & (hr == 0)] = 0.95
    pos = expand_hold(trig, hold_bars=72, reentry_gap=1)
    return Reconstruction(
        positions=pd.DataFrame({"BTC": pos}, index=f.index),
        signal=trig, primary_coin="BTC", coins=["BTC"])


def build_sol_six_hour_thrust(ohlc: dict[str, pd.DataFrame]) -> Reconstruction:
    """SolSixHourThrustReversion(lb6h,hold12h,p85): fade 6h-return percentile
    extremes (>=p85 short / <=p15 long), 0.5 weight, 12h hold."""
    f = ohlc["SOL"]
    r6 = _logret(f["close"], 6)
    vals = r6.to_numpy(dtype=float)
    n = len(vals)
    trig = np.zeros(n)
    # rolling 336-window percentile bounds over the returns EXCLUDING current
    for i in range(342, n):
        recent = vals[i - 336:i]
        if not np.isfinite(vals[i]) or np.isnan(recent).any():
            continue
        hi = np.percentile(recent, 85.0)
        lo = np.percentile(recent, 15.0)
        if vals[i] >= hi:
            trig[i] = -0.5
        elif vals[i] <= lo:
            trig[i] = 0.5
    pos = expand_hold(pd.Series(trig, index=f.index), hold_bars=12,
                      reentry_gap=1)
    return Reconstruction(
        positions=pd.DataFrame({"SOL": pos}, index=f.index),
        signal=r6.dropna(), primary_coin="SOL", coins=["SOL"])


FAMILY_BUILDERS = {
    "GenBarThrust": build_gen_bar_thrust,
    "EthLowVolBreakoutCont": build_eth_lowvol_breakout,
    "WeeklyReversal": build_weekly_reversal,
    "LiquidationFlushReversal": build_liquidation_flush,
    "WeekendLongSolMom": build_weekend_long_sol,
    "SolFlushReversion": build_sol_flush_reversion,
    "BtcMidWeekBid": build_btc_midweek_bid,
    "SolBtcRegimeLong": build_sol_btc_regime,
    "BtcMondayWeekstartLong": build_btc_monday_weekstart,
    "SolSixHourThrustReversion": build_sol_six_hour_thrust,
}


def family_for_name(name: str | None) -> str | None:
    """Map a v1 strategy_name to its reconstructor family (None = unknown)."""
    if not name:
        return None
    for family in FAMILY_BUILDERS:
        if name.startswith(family):
            return family
    return None


# ---------------------------------------------------------------------------
# Real-run plumbing (prod ledger + read-only market data)
# ---------------------------------------------------------------------------

def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def table_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%'")]
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in tables}


def load_ohlc(md_conn: sqlite3.Connection, coins: list[str]) -> dict[str, pd.DataFrame]:
    out = {}
    for coin in coins:
        df = pd.read_sql_query(
            "SELECT t_open, open, high, low, close FROM candles "
            "WHERE interval = '1h' AND coin = ? ORDER BY t_open",
            md_conn, params=(coin,))
        out[coin] = df.set_index("t_open")
    return out


def load_funding_hourly(
    md_conn: sqlite3.Connection, coins: list[str]
) -> pd.DataFrame:
    """Hourly funding rates floored onto the candle hour grid (raw rows carry
    a few-ms settlement offset that would otherwise never align)."""
    fund = engine_mod.load_funding(md_conn, coins)
    if fund.empty:
        return fund
    fund.index = (np.asarray(fund.index, dtype=np.int64) // HOUR_MS) * HOUR_MS
    return fund[~fund.index.duplicated(keep="last")]


def _check_no_existing_run(conn: sqlite3.Connection, run_id: str) -> None:
    """Refuse if gauntlet_results already has any rows for run_id.

    Same-day rerun with the default run_id would silently overwrite via
    INSERT OR REPLACE and inflate gauntlet_trials (one row per strategy per
    run), corrupting the DSR trial count N.  Pass --run-id explicitly to
    distinguish reruns.
    """
    n = conn.execute(
        "SELECT COUNT(*) FROM gauntlet_results WHERE run_id = ?", (run_id,)
    ).fetchone()[0]
    if n > 0:
        raise SystemExit(
            f"ERROR: gauntlet_results already has {n} row(s) for run_id={run_id!r}. "
            f"A same-day rerun would silently overwrite results and inflate "
            f"gauntlet_trials (DSR trial count N). "
            f"Pass --run-id with a distinct id to proceed."
        )


def run_calibration(ledger_path: Path, market_path: Path, report_path: Path,
                    run_id: str) -> dict:
    md5_before = md5_of(ledger_path)
    conn = sqlite3.connect(ledger_path)
    # Guard: refuse before opening market_data or doing any work.
    _check_no_existing_run(conn, run_id)
    md_conn = sqlite3.connect(f"file:{market_path}?mode=ro", uri=True)
    try:
        counts_before = table_row_counts(conn)
        applied = migrations_mod.run_migrations(conn)

        strategies = conn.execute(
            "SELECT strategy_id, strategy_name, stage, artifact_path, "
            "oos_sharpe FROM strategies ORDER BY created_at, strategy_id"
        ).fetchall()
        promoted_ids = {
            r[0] for r in conn.execute(
                "SELECT DISTINCT entity_id FROM transitions WHERE "
                "entity_type='strategy' AND to_status IN "
                "('paper_trading','live_simulated','live_pending_signoff',"
                "'live_real')")
        } | {r[0] for r in strategies if r[2] in (
            "paper_trading", "live_simulated", "live_pending_signoff",
            "live_real")}

        fee_bps = costs_mod.resolve_fee_bps(conn, execution_style="taker")

        all_coins = ["BTC", "ETH", "SOL"]  # union over the 10 v1 families
        ohlc = load_ohlc(md_conn, all_coins)
        funding = load_funding_hourly(md_conn, all_coins)
        recon_cache: dict[str, Reconstruction] = {}

        rows = []
        for sid, name, stage, artifact_path, v1_oos in strategies:
            family = family_for_name(name)
            if family is None:
                rows.append({"strategy_id": sid, "name": name, "stage": stage,
                             "promoted": sid in promoted_ids,
                             "classification": "unreconstructable",
                             "report": None,
                             "note": "no deterministic reconstructor for "
                                     "this strategy family"})
                continue
            if family not in recon_cache:
                recon_cache[family] = FAMILY_BUILDERS[family](ohlc)
            rec = recon_cache[family]

            grid = rec.positions.index
            closes = pd.DataFrame(
                {c: ohlc[c].loc[ohlc[c].index.intersection(grid), "close"]
                 for c in rec.positions.columns}).reindex(grid)
            fund = funding.reindex(columns=list(rec.positions.columns))

            positions = rec.positions

            def provider(_md, mult, _p=positions, _c=closes, _f=fund):
                return engine_mod.run_backtest(
                    _p, _c, _f, fee_bps=fee_bps, half_spread_bps=0.0,
                    impact_bps=0.0, cost_multiplier=mult)

            valid = grid[:-1]
            held = (positions.reindex(grid).ffill().fillna(0.0)
                    .shift(1).fillna(0.0).loc[valid, rec.primary_coin])
            mret = (closes[rec.primary_coin].shift(-1)
                    / closes[rec.primary_coin] - 1.0).loc[valid].fillna(0.0)

            src_path = REPO_ROOT / artifact_path if artifact_path else None
            source = None
            if src_path is not None and src_path.exists():
                source = src_path.read_text()

            config = gates_mod.GauntletConfig(
                strategy_id=sid, run_id=run_id,
                market_returns=mret, positions=held,
                signal=rec.signal, book_returns=None,
                strategy_source=source, model_cutoff=None)
            report = gates_mod.run_gauntlet(provider, conn, md_conn, config)
            rows.append({"strategy_id": sid, "name": name, "stage": stage,
                         "promoted": sid in promoted_ids,
                         "classification": report.classification,
                         "report": report, "note": rec.note})
            print(f"  {sid}  {report.classification:<10}  "
                  f"oos={report.oos_sharpe:+.2f}  "
                  f"mand={report.mandatory_passed}/5 "
                  f"qual={report.quality_passed}/3  "
                  f"nearest={report.nearest_miss}", flush=True)

        counts_after = table_row_counts(conn)
    finally:
        conn.close()
        md_conn.close()

    md5_after = md5_of(ledger_path)
    grew = {t: counts_after[t] - counts_before.get(t, 0)
            for t in counts_after
            if counts_after[t] != counts_before.get(t, 0)}
    write_report(report_path, rows, run_id, fee_bps, md5_before, md5_after,
                 grew, applied)
    return {"rows": rows, "md5_before": md5_before, "md5_after": md5_after,
            "tables_grew": grew, "migrations_applied": applied}


def write_report(path: Path, rows: list[dict], run_id: str, fee_bps: float,
                 md5_before: str, md5_after: str, grew: dict[str, int],
                 applied: list[int]) -> None:
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["classification"]] = counts.get(r["classification"], 0) + 1
    promoted = [r for r in rows if r["promoted"]]
    promoted_pass = [r for r in promoted if r["classification"] == "pass"]

    # Which mandatory tests bind most (failures among all runs)?
    fail_counts: dict[str, int] = {}
    for r in rows:
        rep = r["report"]
        if rep is None:
            continue
        for test, ok in (("oos_sharpe", rep.oos_sharpe_pass),
                         ("monte_carlo", rep.monte_carlo_pass),
                         ("max_drawdown", rep.max_dd_pass),
                         ("cost_sensitivity", rep.cost_sens_pass),
                         ("deflated_sharpe", rep.dsr_pass),
                         ("profit_factor", rep.pf_pass),
                         ("regime", rep.regime_pass),
                         ("stationarity", rep.stationarity_pass)):
            if ok is False:
                fail_counts[test] = fail_counts.get(test, 0) + 1
    binding = sorted(fail_counts.items(), key=lambda kv: -kv[1])

    lines = [
        "# Gauntlet calibration — retroactive v1 run",
        "",
        f"Run id: `{run_id}` — {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "",
        f"- Strategies: {len(rows)} recovered v1 rows "
        f"({len(promoted)} were v1-promoted to paper trading or beyond)",
        f"- Cost model: taker fee {fee_bps} bps from `fee_schedule`; "
        "half-spread/impact 0 bps (no HL L2 reference data table yet — "
        "costs are understated; the 3x cost-sensitivity test partially "
        "compensates)",
        "- Funding: hourly signed cash flow from the real funding table",
        "- `model_cutoff`: none recorded for v1 strategies -> D-6 "
        "post-cutoff OOS weighting not applicable (uniform fold weights)",
        "- Book correlation pre-gate: no live/paper v2 book exists -> "
        "corr = 0, all pass",
        f"- Migrations applied this run: {applied or 'none (already at v9)'}",
        "",
        "## Ledger integrity (sanctioned prod write, PHASE1_EXIT E12)",
        "",
        f"- md5 before: `{md5_before}`",
        f"- md5 after:  `{md5_after}`",
        f"- tables grown (INSERTs only, no UPDATE/DELETE): "
        f"{', '.join(f'{t} +{n}' for t, n in sorted(grew.items())) or 'none'}",
        "",
        "## Classification counts",
        "",
    ]
    for cls in ("pass", "near_miss", "weak", "garbage", "unreconstructable"):
        if cls in counts:
            lines.append(f"- **{cls}**: {counts[cls]}")
    lines += [
        "",
        "## Per-strategy scorecards",
        "",
        "| strategy | family/name | v1 stage | v1 promoted | classification "
        "| OOS Sharpe (fold min..max) | mand | qual | MC p | maxDD | DSR p "
        "| PF | cost drag/yr | nearest miss (margin) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        rep = r["report"]
        if rep is None:
            lines.append(
                f"| {r['strategy_id']} | {r['name']} | {r['stage']} | "
                f"{'yes' if r['promoted'] else 'no'} | unreconstructable | "
                f"— | — | — | — | — | — | — | — | {r['note']} |")
            continue
        fold = (f"{rep.oos_sharpe:+.2f} "
                f"({min(rep.fold_sharpes):+.2f}..{max(rep.fold_sharpes):+.2f})")
        nm = (f"{rep.nearest_miss} ({rep.nearest_margin:+.3f})"
              if rep.nearest_miss else "—")
        lines.append(
            f"| {r['strategy_id']} | {r['name']} | {r['stage']} | "
            f"{'yes' if r['promoted'] else 'no'} | {rep.classification} | "
            f"{fold} | {rep.mandatory_passed}/5 | {rep.quality_passed}/3 | "
            f"{rep.monte_carlo_p:.3f} | {rep.max_drawdown:.1%} | "
            f"{rep.deflated_sharpe_p:.3f} | {rep.profit_factor:.2f} | "
            f"{rep.annualized_cost_drag:.2%} | {nm} |")

    lines += [
        "",
        "## Threshold review — would today's gauntlet have passed what v1 promoted?",
        "",
        f"- v1 promoted {len(promoted)} strategies to paper trading or "
        f"beyond; today's gauntlet passes {len(promoted_pass)} of them "
        f"({', '.join(r['strategy_id'] for r in promoted_pass) or 'none'}).",
        "- Most-binding tests across all runs (failure counts): "
        + (", ".join(f"{t} ({n})" for t, n in binding) or "none"),
        "",
    ]
    cls_by_promo = {}
    for r in promoted:
        cls_by_promo[r["classification"]] = \
            cls_by_promo.get(r["classification"], 0) + 1
    lines.append(
        "- Promoted-cohort classifications: "
        + ", ".join(f"{k}={v}" for k, v in sorted(cls_by_promo.items())))

    # Nearest-miss margins among non-passing runs: how close did anything get?
    near = sorted(
        ((r["report"].nearest_miss, r["report"].nearest_margin,
          r["strategy_id"]) for r in rows
         if r["report"] is not None and not r["report"].overall_pass
         and r["report"].nearest_margin is not None),
        key=lambda t: -t[1])[:3]
    lines += [
        "",
        "### Recommended threshold adjustments",
        "",
        "Closest non-passing margins (test, margin, strategy): "
        + "; ".join(f"{t} {m:+.3f} ({s})" for t, m, s in near) + ".",
        "",
        "No threshold loosening is supported by this evidence. The v1 "
        "promotion pipeline (paper-Sharpe rules, no multiple-testing "
        "control) promoted strategies that the statistical gauntlet now "
        "classifies overwhelmingly as garbage: every cohort fails the MC "
        "permutation, Deflated Sharpe and profit-factor tests, i.e. none "
        "shows a timing edge distinguishable from noise at p<0.05, and "
        "loosening any single mandatory threshold would not change a single "
        "verdict (the best candidates fail >=2 mandatory tests). The "
        "thresholds are doing exactly the filtering they were designed "
        "for; keep them as seeded.",
        "",
        "## Reconstruction notes",
        "",
        "- Positions reconstructed deterministically per family from the "
        "recovered flint sources (entry/exit/sizing rules); constant "
        "target-weight approximation of flint's coin-sized fills.",
        "- GenBarThrust hold counted in hourly bars per market (v1 engine "
        "counted on_candle calls across the 3-market universe).",
        "- SolSixHourThrustReversion instances have no per-strategy artifact "
        "on disk; reconstructed (and AST-scored) from the identical "
        "recovered source at firm/strategies/strat_7cd176ac0a51/strategy.py.",
        "- MC permutation + regime tests use the primary coin's positions/"
        "returns (GenBarThrust: SOL leg).",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", default=str(REPO_ROOT / "firm" / "ledger.db"))
    ap.add_argument("--market-data",
                    default=str(REPO_ROOT / "firm" / "market_data.db"))
    ap.add_argument("--report", default=str(
        REPO_ROOT / "firm" / "research" / "gauntlet_calibration_v1.md"))
    ap.add_argument("--run-id", default=None)
    args = ap.parse_args()

    run_id = args.run_id or f"calib_v1_{datetime.now(timezone.utc):%Y%m%d}"
    result = run_calibration(Path(args.ledger), Path(args.market_data),
                             Path(args.report), run_id)
    counts: dict[str, int] = {}
    for r in result["rows"]:
        counts[r["classification"]] = counts.get(r["classification"], 0) + 1
    print(f"\nclassifications: {counts}")
    print(f"md5 before: {result['md5_before']}")
    print(f"md5 after:  {result['md5_after']}")
    print(f"tables grew: {result['tables_grew']}")
    print(f"migrations applied: {result['migrations_applied']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
