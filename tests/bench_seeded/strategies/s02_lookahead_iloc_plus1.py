"""Seeded bug: look-ahead via positional index +1 (df.iloc[i + 1]).

Iterates bar-by-bar but reads the NEXT row's close inside the loop, so each
decision peeks one bar into the future.
"""
import pandas as pd


def strategy(df: pd.DataFrame) -> pd.Series:
    out = []
    for i in range(len(df)):
        if i + 1 < len(df):
            # BUG: df.iloc[i + 1] is the future bar.
            nxt = df["close"].iloc[i + 1]
            cur = df["close"].iloc[i]
            out.append(1.0 if nxt > cur else -1.0)
        else:
            out.append(0.0)
    return pd.Series(out, index=df.index)
