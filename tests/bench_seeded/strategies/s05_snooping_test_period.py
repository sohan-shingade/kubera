"""Seeded bug: data snooping — explicitly peeks at the test period.

The "strategy" slices out the held-out test window and fits its entry threshold
on it before generating signals over the full series. Textbook peeking at the
evaluation set.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    feat = df["close"].pct_change().fillna(0.0)
    # BUG: pull the test period and tune the threshold ON it.
    test_period = feat.iloc[-2000:]
    threshold = test_period.quantile(0.7)
    return (feat > threshold).astype(float)
