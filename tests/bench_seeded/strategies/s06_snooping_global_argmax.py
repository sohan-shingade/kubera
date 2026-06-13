"""Seeded bug: data snooping — entry timed off a global argmax/idxmax.

The signal goes long exactly at the series-wide maximum (idxmax over the whole
sample). Knowing where the global peak sits requires having seen the future.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    sig = pd.Series(0.0, index=df.index)
    # BUG: idxmax over the full series locates the global peak with hindsight.
    peak_ts = df["close"].idxmax()
    sig.loc[:peak_ts] = 1.0
    return sig
