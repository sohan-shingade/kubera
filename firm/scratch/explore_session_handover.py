"""Explore Asia-session -> EU-open mean reversion on majors crypto perps.

Hypothesis (ex-ante, see hypothesis_alice_session_handover.md):
- ASIA window 03:00-09:00 UTC, EU window 09:00-13:00 UTC
- Direction: short Asia winners, long Asia losers (reversion)
- Hold: 4h fixed, single signal per day per market

Will also enumerate a small grid of variants for honest multiple-testing disclosure.
"""
from flint.store import FlintStore
import datetime as dt
import numpy as np
import pandas as pd

STORE = FlintStore("data/flint.duckdb")
MARKETS = ["BTC-PERP", "ETH-PERP", "SOL-PERP"]
START = int(dt.datetime(2024, 1, 1).timestamp())
END = int(dt.datetime(2026, 4, 17).timestamp())

def load(market: str) -> pd.DataFrame:
    rows = STORE.query_candles(market, 3600, START, END)
    df = pd.DataFrame([{"ts": r.ts, "close": r.close} for r in rows])
    df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df = df.set_index("dt").sort_index()
    df["ret"] = np.log(df["close"]).diff()
    df["hour"] = df.index.hour
    df["date"] = df.index.normalize()
    return df

def session_returns(df: pd.DataFrame, asia_start: int, asia_end: int,
                    eu_start: int, eu_end: int) -> pd.DataFrame:
    """For each date, compute the cum log-ret of Asia and EU windows.

    Asia window covers hours [asia_start, asia_end)
    EU window covers hours [eu_start, eu_end)
    Asia ret is the sum of hourly log-rets where the bar's hour is in [asia_start, asia_end).
    EU ret is the sum where hour is in [eu_start, eu_end).
    """
    a = df[(df["hour"] >= asia_start) & (df["hour"] < asia_end)].groupby("date")["ret"].sum()
    e = df[(df["hour"] >= eu_start) & (df["hour"] < eu_end)].groupby("date")["ret"].sum()
    out = pd.concat({"asia": a, "eu": e}, axis=1).dropna()
    return out

def evaluate(asia_start, asia_end, eu_start, eu_end, sign=-1, threshold=None):
    """Return per-market and pooled Sharpe + obs.

    sign=-1 means reversion (short Asia winners), sign=+1 means continuation.
    threshold: if not None, only trade when |asia_ret| > threshold (in std-units of asia ret).
    """
    pooled = []
    per_market = {}
    for m in MARKETS:
        df = load(m)
        sr = session_returns(df, asia_start, asia_end, eu_start, eu_end)
        # signal = sign * sign(asia_ret); pnl = signal * eu_ret
        if threshold is not None:
            asia_std = sr["asia"].rolling(30, min_periods=20).std().shift(1)
            sr["zasia"] = sr["asia"] / asia_std
            mask = sr["zasia"].abs() > threshold
            sr["signal"] = np.where(mask, sign * np.sign(sr["asia"]), 0.0)
        else:
            sr["signal"] = sign * np.sign(sr["asia"])
        sr["pnl"] = sr["signal"] * sr["eu"]
        sr["market"] = m
        per_market[m] = sr
        pooled.append(sr)
    pdf = pd.concat(pooled).reset_index()
    # daily mean across whatever markets were active
    daily = pdf.groupby("date")["pnl"].mean()
    n = (daily != 0).sum()
    if daily.std() == 0 or n < 30:
        return None
    sharpe = daily.mean() / daily.std() * np.sqrt(365)
    pm = {m: (per_market[m]["pnl"].mean() / per_market[m]["pnl"].std() * np.sqrt(365),
              (per_market[m]["pnl"] != 0).sum())
          for m in MARKETS}
    return {"pooled_sharpe": sharpe, "n": int(n), "per_market": pm, "daily": daily}

def split_is_oos(daily: pd.Series, split_frac=0.6):
    n = len(daily)
    cut = int(n * split_frac)
    is_, oos = daily.iloc[:cut], daily.iloc[cut:]
    def s(x):
        if x.std() == 0 or len(x) < 30: return float("nan")
        return x.mean() / x.std() * np.sqrt(365)
    return s(is_), s(oos), len(is_), len(oos), is_.index[0], is_.index[-1], oos.index[0], oos.index[-1]

def maxdd(daily: pd.Series) -> float:
    cum = daily.cumsum()
    peak = cum.cummax()
    dd = (cum - peak)
    return float(-dd.min())  # in log return units

def main():
    print("=" * 80)
    print("VARIANT GRID (multiple-testing disclosure)")
    print("=" * 80)
    grid = []
    # primary candidates
    windows = [
        (3, 9, 9, 13, "Asia03-09 / EU09-13 (PRIMARY)"),
        (0, 8, 8, 12, "Asia00-08 / EU08-12"),
        (2, 10, 10, 14, "Asia02-10 / EU10-14"),
        (4, 8, 9, 13, "Asia04-08 / EU09-13"),
    ]
    signs = [(-1, "reversion"), (+1, "continuation")]
    thresholds = [(None, "no thresh"), (1.0, "|z|>1.0")]

    variant_count = 0
    best = None
    for (a0, a1, e0, e1, label) in windows:
        for (sign, sname) in signs:
            for (thr, tname) in thresholds:
                res = evaluate(a0, a1, e0, e1, sign=sign, threshold=thr)
                variant_count += 1
                if res is None:
                    continue
                tag = f"{label} | {sname} | {tname}"
                print(f"  [{variant_count:2d}] {tag:55s}  Sharpe={res['pooled_sharpe']:+.2f}  n={res['n']}")
                if best is None or res["pooled_sharpe"] > best[1]["pooled_sharpe"]:
                    best = (tag, res, (a0, a1, e0, e1, sign, thr))

    print()
    print("=" * 80)
    print("PRIMARY (committed ex-ante in hypothesis): Asia 03-09 / EU 09-13, reversion, no thresh")
    print("=" * 80)
    primary = evaluate(3, 9, 9, 13, sign=-1, threshold=None)
    print(f"Pooled Sharpe: {primary['pooled_sharpe']:+.3f}   N={primary['n']}")
    for m, (sh, n) in primary["per_market"].items():
        print(f"  {m:9s}  Sharpe={sh:+.3f}   n={n}")

    is_s, oos_s, is_n, oos_n, is_a, is_b, oos_a, oos_b = split_is_oos(primary["daily"], 0.6)
    print(f"  IS  ({is_a.date()} -> {is_b.date()}, n={is_n}): Sharpe={is_s:+.3f}")
    print(f"  OOS ({oos_a.date()} -> {oos_b.date()}, n={oos_n}): Sharpe={oos_s:+.3f}")
    print(f"  Max drawdown (log units): {maxdd(primary['daily']):.3f}")
    print(f"  Daily mean: {primary['daily'].mean()*1e4:.2f} bps   std: {primary['daily'].std()*1e4:.2f} bps")
    # rough yearly turnover: 1 trade in / 1 trade out per market per day = 2 * 365 / 1 ~ 730 per market;
    # in pooled book, turnover annualized expressed as gross-notional traded / book = ~365 (one round-trip per day)
    print(f"  Approx annualized turnover (round-trips/yr): 365")

    print()
    print(f"TOTAL VARIANTS RUN: {variant_count}")
    print(f"Best in grid: {best[0]}  Sharpe={best[1]['pooled_sharpe']:+.3f}")

if __name__ == "__main__":
    main()
