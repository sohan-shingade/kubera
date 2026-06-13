"""Seeded bug: look-ahead via negative shift (uses NEXT bar's close).

A momentum signal that — instead of shifting the held weight FORWARD by one bar
(the no-lookahead convention) — shifts the PRICE BACKWARD with shift(-1), so the
signal at bar t is computed from close[t+1]. Classic future-data leak.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    # BUG: close.shift(-1) pulls tomorrow's price into today's signal.
    future_close = df["close"].shift(-1)
    mom = future_close / df["close"] - 1.0
    return (mom > 0).astype(float)
