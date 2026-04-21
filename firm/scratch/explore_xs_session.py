"""Cross-sectional variant: rank the 3 markets by Asia-window cumulative log-return.

Long the most-down market in Asia, short the most-up market in Asia, hold for the EU window 09-13 UTC.
This is a dollar-neutral within-universe reversion play.
"""
from flint.store import FlintStore
import datetime as dt
import numpy as np
import pandas as pd

STORE = FlintStore("data/flint.duckdb")
MARKETS = ["BTC-PERP", "ETH-PERP", "SOL-PERP"]
START = int(dt.datetime(2024, 1, 1).timestamp())
END = int(dt.datetime(2026, 4, 17).timestamp())

def load(market):
    rows = STORE.query_candles(market, 3600, START, END)
    df = pd.DataFrame([{"ts": r.ts, "close": r.close} for r in rows])
    df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df = df.set_index("dt").sort_index()
    df["ret"] = np.log(df["close"]).diff()
    df["hour"] = df.index.hour
    df["date"] = df.index.normalize()
    return df

def session_returns(df, asia_start, asia_end, eu_start, eu_end):
    a = df[(df["hour"] >= asia_start) & (df["hour"] < asia_end)].groupby("date")["ret"].sum()
    e = df[(df["hour"] >= eu_start) & (df["hour"] < eu_end)].groupby("date")["ret"].sum()
    return pd.concat({"asia": a, "eu": e}, axis=1).dropna()

def evaluate_xs(asia_start, asia_end, eu_start, eu_end):
    panels = {}
    for m in MARKETS:
        sr = session_returns(load(m), asia_start, asia_end, eu_start, eu_end)
        sr.columns = [f"{m}_{c}" for c in sr.columns]
        panels[m] = sr
    df = pd.concat(panels.values(), axis=1).dropna()
    asia_cols = [f"{m}_asia" for m in MARKETS]
    eu_cols = [f"{m}_eu" for m in MARKETS]
    asia = df[asia_cols].copy()
    eu = df[eu_cols].copy()
    asia.columns = MARKETS
    eu.columns = MARKETS
    # cross-section reversion: long min(asia), short max(asia), middle 0
    sig = pd.DataFrame(0.0, index=asia.index, columns=MARKETS)
    for d, row in asia.iterrows():
        ranked = row.rank()  # 1=lowest
        sig.loc[d, ranked.idxmin()] = +1.0
        sig.loc[d, ranked.idxmax()] = -1.0
    pnl_per = sig * eu
    daily_pnl = pnl_per.sum(axis=1) / 2.0  # dollar-neutral, 0.5 capital each leg
    n = (daily_pnl != 0).sum()
    if daily_pnl.std() == 0:
        return None
    sh = daily_pnl.mean() / daily_pnl.std() * np.sqrt(365)
    return {"sharpe": sh, "n": int(n), "daily": daily_pnl, "sig": sig, "eu": eu}

def split_is_oos(daily, frac=0.6):
    n = len(daily)
    cut = int(n*frac)
    is_, oos = daily.iloc[:cut], daily.iloc[cut:]
    def s(x):
        if x.std()==0 or len(x)<30: return float("nan")
        return x.mean()/x.std()*np.sqrt(365)
    return s(is_), s(oos), len(is_), len(oos)

def main():
    print("Cross-sectional Asia-session reversion (dollar-neutral 3-market)")
    print("=" * 70)
    for (a0,a1,e0,e1,label) in [
        (3, 9, 9, 13, "Asia03-09 / EU09-13 (PRIMARY)"),
        (0, 8, 8, 12, "Asia00-08 / EU08-12"),
        (2, 10, 10, 14, "Asia02-10 / EU10-14"),
        (4, 8, 9, 13, "Asia04-08 / EU09-13"),
    ]:
        res = evaluate_xs(a0, a1, e0, e1)
        is_s, oos_s, n_is, n_oos = split_is_oos(res["daily"])
        print(f"{label:42s}  Sharpe={res['sharpe']:+.2f} (n={res['n']})  IS={is_s:+.2f} (n={n_is}) OOS={oos_s:+.2f} (n={n_oos})")

    # Single-market diagnostic: per-market reversion of (Asia 03-09) -> (EU 09-13)
    print()
    print("Per-market time-series reversion (sign(asia_03_09) * eu_09_13):")
    for m in MARKETS:
        sr = session_returns(load(m), 3, 9, 9, 13)
        sig = -np.sign(sr["asia"])
        pnl = sig * sr["eu"]
        is_, oos = pnl.iloc[:int(len(pnl)*0.6)], pnl.iloc[int(len(pnl)*0.6):]
        is_sh = is_.mean()/is_.std()*np.sqrt(365)
        oos_sh = oos.mean()/oos.std()*np.sqrt(365)
        full_sh = pnl.mean()/pnl.std()*np.sqrt(365)
        print(f"  {m:10s} full Sharpe={full_sh:+.2f}  IS={is_sh:+.2f}  OOS={oos_sh:+.2f}")

if __name__ == "__main__":
    main()
