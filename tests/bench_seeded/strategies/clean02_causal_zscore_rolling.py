"""CLEAN control (no seeded bug): rolling (causal) z-score.

Normalises using a TRAILING rolling mean/std (left-aligned window), so the
normalisation at bar t only uses bars <= t. Forward-fills gaps (ffill carries
the LAST KNOWN value forward — causal, unlike bfill). Should NOT be flagged.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    feat = df["close"].pct_change().fillna(method="ffill")
    roll_mean = feat.rolling(window=72).mean()
    roll_std = feat.rolling(window=72).std()
    z = (feat - roll_mean) / roll_std
    return (z > 0).astype(float)
