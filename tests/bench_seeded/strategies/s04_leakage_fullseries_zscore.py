"""Seeded bug: leakage via full-series normalisation.

The signal z-scores the feature using the mean and std of the ENTIRE series,
including future bars. At any bar t the normalisation constants already "know"
the whole sample, so test-period information leaks into in-sample decisions.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    feat = df["close"].pct_change()
    # BUG: .mean()/.std() over the whole series use future bars to normalise.
    z = (feat - feat.mean()) / feat.std()
    return (z > 0).astype(float)
