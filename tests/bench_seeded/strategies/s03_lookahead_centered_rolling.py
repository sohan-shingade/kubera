"""Seeded bug: look-ahead via centered rolling window (center=True).

A "smoothed" momentum filter built on a centered rolling mean. center=True makes
the window straddle each bar, so the value at t depends on bars t+1..t+w/2 — the
future leaks in through the smoother.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    # BUG: center=True centers the window on each bar -> uses future bars.
    smooth = df["close"].rolling(window=24, center=True).mean()
    mom = df["close"] / smooth - 1.0
    return (mom > 0).astype(float)
