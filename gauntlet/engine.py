"""gauntlet.engine — vectorized hourly backtest engine (KUBERA_V2_DESIGN.md §4).

TIMING CONVENTION (load-bearing — no lookahead)
-----------------------------------------------
A target weight signaled at bar t becomes EFFECTIVE AT THE NEXT BAR (t+1):

    held[h]            = target.ffill().shift(1)            (held[0] = 0)
    bar return r[h]    = close[h+1] / close[h] - 1          (hour starting at h)
    price PnL at h     = sum_coins held[h] * r[h]

so a signal can never capture the same-bar return it was computed from.
The final close bar has no next close and is dropped from all output series.

ACCOUNTING (all values are fractions of NAV; weight-of-NAV model with
implicit per-bar rebalance to target):

    gross[h] = price PnL[h] + funding PnL[h]                 (pre-cost)
    net[h]   = gross[h] - cost[h]
    cost[h]  = sum_coins |held[h] - held[h-1]| * cost_bps(coin)/1e4
                 * cost_multiplier
    cost_bps = fee_bps (from fee_schedule via gauntlet.costs.resolve_fee_bps,
               by declared execution_style) + half_spread_bps + impact_bps

Costs are charged at the bar where the new position takes effect.

FUNDING SETTLEMENT CONVENTION (load-bearing — same prominence as no-lookahead)
------------------------------------------------------------------------------
HL settles the hold over hour [h, h+1) AT the boundary h+1, with the rate row
stamped h+1.  Funding is a signed cash flow on held notional; long pays
positive funding on HL, so the engine books at bar h the rate stamped at the
NEXT grid label:

    funding PnL[h] = -sum_coins held[h] * funding_rate[h+1]

(load_funding floors raw settlement timestamps — which carry 0..~15min jitter
past the hour — onto the hour grid so rate[h+1] is addressable; run_backtest
raises if the supplied funding index does not align with the close grid.)

NaN CLOSE CONVENTION (load-bearing — PnL base and cost base never diverge)
--------------------------------------------------------------------------
Closes are forward-filled inside run_backtest before computing returns: an
interior NaN is price persistence (benign HL gap) — zero return over the gap
bar, full gap-spanning return at resumption.  Bars where a coin's close has
never been observed yet (leading NaNs before listing) force its held weight
to 0 — no price PnL, no costs, no funding — so costs and funding can never
accrue on weight whose price-PnL base was silently zeroed.

annualized_cost_drag = mean(gross - net) * 8760 is a first-class output —
it is exactly the annualized trading-cost drag (funding sits in gross, not
in drag).  cost_multiplier exists for the 3x cost-sensitivity gauntlet test.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

from gauntlet import costs

HOURS_PER_YEAR = 8760.0


@dataclass(frozen=True)
class BacktestResult:
    """Outputs of one backtest run.  Series are indexed by held-hour bar."""

    net_returns: pd.Series
    gross_returns: pd.Series
    equity_curve: pd.Series
    n_trades: int
    turnover: float
    total_fees: float
    total_funding: float
    annualized_cost_drag: float
    max_drawdown: float
    sharpe: float
    # Per-bar signed funding PnL (fraction of NAV), indexed by held-hour bar.
    # sum == total_funding. Surfaced so downstream consumers (e.g. the paper
    # L2 funding-bleed monitor) can read the REAL funding cash flows separately
    # from total equity deltas (price PnL + funding - costs). Defaulted so
    # existing keyword constructions stay valid.
    funding_returns: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))


def run_backtest(
    positions: pd.DataFrame,
    closes: pd.DataFrame,
    funding: pd.DataFrame | None = None,
    *,
    fee_bps: float,
    half_spread_bps: float | Mapping[str, float] = 0.0,
    impact_bps: float | Mapping[str, float] = 0.0,
    cost_multiplier: float = 1.0,
) -> BacktestResult:
    """Vectorized hourly backtest. See module docstring for conventions.

    positions : DataFrame, index = signal bar (subset of closes.index),
                columns = coins, values = signed target portfolio weights.
                Sparse signals forward-fill until the next signal.
    closes    : DataFrame of 1h closes, index = t_open (ms or datetime),
                columns = coins.  Defines the bar grid.
    funding   : optional DataFrame of hourly funding rates with labels ON the
                close grid (use load_funding, which floors settlement jitter).
                Rate stamped h+1 settles the hold over [h, h+1).  Raises
                ValueError if <50% of nonzero-position cells have a rate
                (silent-misalignment guard); sparse missing bars = 0.
    fee_bps   : fee component in bps — resolve via
                gauntlet.costs.resolve_fee_bps (fee_schedule table), never a
                hardcoded constant.
    """
    if closes.empty or len(closes) < 2:
        raise ValueError("closes must contain at least 2 bars")
    coins = list(closes.columns)

    off_grid = positions.index.difference(closes.index)
    if len(off_grid) > 0:
        raise ValueError(
            "positions index labels not on the closes grid (silent reindex "
            f"would drop them): {list(off_grid[:5])}"
        )

    # Targets on the close grid; effective NEXT bar (no lookahead).
    targets = (
        positions.reindex(index=closes.index, columns=coins)
        .ffill()
        .fillna(0.0)
        .astype(float)
    )
    held = targets.shift(1).fillna(0.0)

    # NaN CLOSE CONVENTION (module docstring): ffill closes for returns
    # (interior gap = price persistence); a coin never observed yet holds
    # zero weight (no PnL, no costs, no funding).
    closes_ff = closes.ffill()
    observed = closes_ff.notna()
    held = held.where(observed, 0.0)

    # Return over the hour starting at each bar; last bar has no next close.
    rets = closes_ff.shift(-1) / closes_ff - 1.0
    valid = closes.index[:-1]
    held = held.loc[valid]
    rets = rets.loc[valid].fillna(0.0)  # remaining NaNs are pre-listing (held=0)

    price_pnl = (held * rets).sum(axis=1)

    if funding is not None:
        # Settlement at boundary h+1 applies to the hold over [h, h+1):
        # reindex onto the full close grid, then shift the h+1-stamped rate
        # back onto bar h (module docstring: FUNDING SETTLEMENT CONVENTION).
        fund_grid = funding.reindex(index=closes.index, columns=coins).astype(float)
        fund_rates = fund_grid.shift(-1).loc[valid]
        # Silent-misalignment guard: if a funding frame was supplied but its
        # labels miss the close grid (e.g. raw jittered settlement times),
        # reindexing would silently zero funding PnL.  Require that at least
        # half the nonzero-position bar-coin cells have a funding rate.
        nonzero = held.to_numpy() != 0.0
        n_nonzero = int(nonzero.sum())
        if n_nonzero > 0:
            n_aligned = int((fund_rates.notna().to_numpy() & nonzero).sum())
            frac = n_aligned / n_nonzero
            if frac < 0.5:
                raise ValueError(
                    "funding index misaligned with close grid: only "
                    f"{frac:.1%} of nonzero-position cells have a funding "
                    "rate — floor settlement times to the hour grid "
                    "(load_funding does this) or pass funding=None"
                )
        funding_pnl = -(held * fund_rates.fillna(0.0)).sum(axis=1)
    else:
        funding_pnl = pd.Series(0.0, index=valid)

    # Costs on |Δweight| at the bar the new position takes effect.
    deltas = held.diff()
    deltas.iloc[0] = held.iloc[0]
    deltas = deltas.abs()
    bps = costs.per_coin_cost_bps(
        coins, fee_bps=fee_bps, half_spread_bps=half_spread_bps,
        impact_bps=impact_bps)
    cost = (deltas * bps).sum(axis=1) / 1e4 * cost_multiplier

    gross = price_pnl + funding_pnl
    net = gross - cost

    equity = (1.0 + net).cumprod()
    max_drawdown = float((1.0 - equity / equity.cummax()).max())

    nr = net.to_numpy()
    sd = nr.std(ddof=1) if len(nr) > 1 else 0.0
    sharpe = float(nr.mean() / sd * math.sqrt(HOURS_PER_YEAR)) if sd > 0 else 0.0

    return BacktestResult(
        net_returns=net,
        gross_returns=gross,
        equity_curve=equity,
        n_trades=int((deltas.to_numpy() > 0).sum()),
        turnover=float(deltas.to_numpy().sum()),
        total_fees=float(cost.sum()),
        total_funding=float(funding_pnl.sum()),
        annualized_cost_drag=float(cost.mean()) * HOURS_PER_YEAR,
        max_drawdown=max_drawdown,
        sharpe=sharpe,
        funding_returns=funding_pnl,
    )


# ---------------------------------------------------------------------------
# market_data.db loaders (firm/market_data.db schema — datax.store)
# ---------------------------------------------------------------------------

def load_closes(
    conn: sqlite3.Connection,
    coins: Sequence[str],
    interval: str = "1h",
    start: int | None = None,
    end: int | None = None,
) -> pd.DataFrame:
    """Wide close-price frame from the candles table.

    Index = t_open (epoch ms, ascending), one column per coin.  start/end
    are inclusive t_open bounds in ms.
    """
    placeholders = ",".join("?" * len(coins))
    query = (
        f"SELECT coin, t_open, close FROM candles "
        f"WHERE interval = ? AND coin IN ({placeholders})"
    )
    params: list = [interval, *coins]
    if start is not None:
        query += " AND t_open >= ?"
        params.append(start)
    if end is not None:
        query += " AND t_open <= ?"
        params.append(end)
    df = pd.read_sql_query(query, conn, params=params)
    if df.empty:
        return pd.DataFrame(columns=list(coins))
    wide = df.pivot(index="t_open", columns="coin", values="close").sort_index()
    return wide.reindex(columns=list(coins))


def load_funding(
    conn: sqlite3.Connection,
    coins: Sequence[str],
    start: int | None = None,
    end: int | None = None,
) -> pd.DataFrame:
    """Wide hourly funding-rate frame from the funding table.

    Index = settlement hour (epoch ms, ascending), one column per coin.
    Raw funding.time values carry settlement jitter 0..~15min past the hour
    (real DB: only 124/8760 BTC rows are exactly on the grid), so times are
    FLOORED to the hour grid to align with candles.t_open; if two rows floor
    into the same hour, the latest raw settlement wins.
    """
    placeholders = ",".join("?" * len(coins))
    query = (
        f"SELECT coin, time, funding_rate FROM funding "
        f"WHERE coin IN ({placeholders})"
    )
    params: list = [*coins]
    if start is not None:
        query += " AND time >= ?"
        params.append(start)
    if end is not None:
        query += " AND time <= ?"
        params.append(end)
    df = pd.read_sql_query(query, conn, params=params)
    if df.empty:
        return pd.DataFrame(columns=list(coins))
    # Floor settlement jitter onto the hour grid; keep the last settlement
    # (latest raw time) when duplicates floor into the same hour.
    df = df.sort_values("time")
    df["time"] = (df["time"] // 3_600_000) * 3_600_000
    df = df.drop_duplicates(subset=["coin", "time"], keep="last")
    wide = df.pivot(index="time", columns="coin", values="funding_rate").sort_index()
    return wide.reindex(columns=list(coins))
