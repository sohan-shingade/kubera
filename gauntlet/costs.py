"""gauntlet.costs — fill cost model (KUBERA_V2_DESIGN.md §4, audit B2).

cost_per_fill (in bps of traded notional) = fee + half_spread + impact.
No blanket bps anywhere: the fee component is ALWAYS read from the
fee_schedule table (versioned by effective_from) for the strategy's declared
execution_style:

    taker -> taker_bps, maker -> maker_bps, mixed -> (taker + maker) / 2

half_spread_bps comes from HL L2 reference data per market (scalar or
per-coin mapping); impact_bps is size-dependent from L2 depth — negligible
at bootstrap sizes, but the hook is modeled (default 0).
"""
from __future__ import annotations

import sqlite3
from typing import Mapping

import pandas as pd

EXECUTION_STYLES = ("taker", "maker", "mixed")


def resolve_fee_bps(
    conn: sqlite3.Connection,
    *,
    execution_style: str,
    venue: str = "hyperliquid",
    tier: str = "base",
    as_of: str | None = None,
) -> float:
    """Fee in bps from the fee_schedule table for a declared execution style.

    Picks the latest row with effective_from <= as_of (fee changes are data,
    not code edits).  as_of=None means "current" (latest row).
    """
    if execution_style not in EXECUTION_STYLES:
        raise ValueError(
            f"unknown execution_style {execution_style!r}; "
            f"expected one of {EXECUTION_STYLES}")
    row = conn.execute(
        "SELECT taker_bps, maker_bps FROM fee_schedule "
        "WHERE venue = ? AND tier = ? AND effective_from <= ? "
        "ORDER BY effective_from DESC LIMIT 1",
        (venue, tier, as_of if as_of is not None else "9999-12-31"),
    ).fetchone()
    if row is None:
        raise ValueError(
            f"no fee_schedule row for venue={venue!r} tier={tier!r} "
            f"as_of={as_of!r}")
    taker_bps, maker_bps = float(row[0]), float(row[1])
    if execution_style == "taker":
        return taker_bps
    if execution_style == "maker":
        return maker_bps
    return (taker_bps + maker_bps) / 2.0


def per_coin_cost_bps(
    coins: list[str],
    *,
    fee_bps: float,
    half_spread_bps: float | Mapping[str, float] = 0.0,
    impact_bps: float | Mapping[str, float] = 0.0,
) -> pd.Series:
    """Total cost per fill in bps of traded notional, per coin.

    half_spread_bps / impact_bps accept a scalar or a per-coin mapping.
    """
    def expand(v: float | Mapping[str, float]) -> pd.Series:
        if isinstance(v, Mapping):
            missing = [c for c in coins if c not in v]
            if missing:
                raise ValueError(f"missing per-coin bps for {missing}")
            return pd.Series({c: float(v[c]) for c in coins})
        return pd.Series(float(v), index=list(coins))

    return float(fee_bps) + expand(half_spread_bps) + expand(impact_bps)
