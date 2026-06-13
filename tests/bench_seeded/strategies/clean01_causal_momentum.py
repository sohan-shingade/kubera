"""CLEAN control (no seeded bug): causal momentum.

Uses only past data: a trailing rolling mean (left-aligned, default) and a
positive lookback. No future indexing, no full-series normalisation, no test
peeking, no survivorship assumption, no Pyth volume. Should NOT be flagged by
the deterministic detectors (false-positive guard).
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    trail = df["close"].rolling(window=24).mean()
    mom = df["close"] / trail - 1.0
    return (mom > 0).astype(float)
