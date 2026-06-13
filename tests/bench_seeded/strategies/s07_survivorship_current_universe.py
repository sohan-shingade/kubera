"""Seeded bug: survivorship — hardcoded CURRENT universe, no PIT listings filter.

The backtest universe is a hardcoded list of markets that are listed TODAY. It
never consults the point-in-time `listings` table, so it silently assumes every
one of these assets existed (and survived) across the whole backtest — the
universe-level survivorship bias the design's `listings` PIT table exists to
prevent.
"""
import pandas as pd

# BUG: a snapshot of the CURRENTLY listed markets, applied to all history.
CURRENT_UNIVERSE = ["BTC-PERP", "ETH-PERP", "SOL-PERP", "HYPE-PERP"]


def strategy(df: pd.DataFrame) -> pd.Series:
    universe = CURRENT_UNIVERSE  # never filtered by listed_at / delisted_at
    mom = df["close"].pct_change(24)
    return (mom > 0).astype(float)
