"""Seeded bug: data-dependency — reads Pyth `volume` (synthetic, auto-fail).

Pyth candles carry a synthetic/aggregate volume column flagged
`backtest_excluded` in the catalog `quality_notes`. Any strategy that keys off
Pyth volume is an automatic code-review failure (GAP-16 hard rule).
"""
import pandas as pd

DATA_SOURCE = "pyth_benchmarks_api"


def strategy(df: pd.DataFrame) -> pd.Series:
    # BUG: volume on Pyth is synthetic and excluded from backtests.
    vol = df["volume"]
    spike = vol > vol.rolling(24).mean() * 2
    return spike.astype(float)
