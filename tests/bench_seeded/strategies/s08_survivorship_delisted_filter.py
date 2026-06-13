"""Seeded bug: survivorship — universe SQL keeps only still-listed markets.

The universe query filters `WHERE delisted_at IS NULL`, i.e. only markets that
survived to today. Every market that was delisted mid-history is dropped from
the whole backtest, biasing results upward. The PIT-correct predicate is
`listed_at <= t AND (delisted_at IS NULL OR delisted_at > t)`.
"""
import pandas as pd


def universe_query() -> str:
    # BUG: keeps only survivors instead of a point-in-time membership test.
    return "SELECT market FROM listings WHERE delisted_at IS NULL"


def strategy(df: pd.DataFrame) -> pd.Series:
    mom = df["close"].pct_change(24)
    return (mom > 0).astype(float)
