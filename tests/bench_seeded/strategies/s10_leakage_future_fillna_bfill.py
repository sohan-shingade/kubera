"""Seeded bug: leakage via backward fill (bfill pulls future values back).

Missing feature values are filled with `method="bfill"`, which propagates the
NEXT observed value backward in time. At a gap bar the feature already contains a
value that will only be known in the future — a subtle look-ahead leak.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    feat = df["close"].pct_change()
    # BUG: bfill back-propagates future observations into the gap bars.
    feat = feat.fillna(method="bfill")
    return (feat > 0).astype(float)
