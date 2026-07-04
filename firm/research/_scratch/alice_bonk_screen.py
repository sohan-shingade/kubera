"""IS-only screen of the 6 pre-registered BONK thrust-continuation variants.

z in {2.0, 2.5} x hold in {12, 24, 48}h. IS 2023-11-01 -> 2024-12-31.
Entry at close of |z|>thr hourly bar, FOLLOW direction, vol-scaled size
(40% target, 168h RV, cap 0.95), timed exit after H bars. Fees 5bp/side, rf=5%.
"""
import datetime
import numpy as np
from flint.store import FlintStore

IS_START = int(datetime.datetime(2023, 11, 1, tzinfo=datetime.timezone.utc).timestamp())
IS_END = int(datetime.datetime(2024, 12, 31, 23, tzinfo=datetime.timezone.utc).timestamp())

store = FlintStore("data/flint.duckdb")
rows = store.query_candles("BONK-PERP", 3600, IS_START, IS_END)
closes = np.array([r["close"] if isinstance(r, dict) else r.close for r in rows], dtype=float)
print("IS bars:", len(closes))

logr = np.concatenate([[0.0], np.diff(np.log(closes))])
HOURS_YR = 8760.0
FEE = 0.0005
RF = 0.05
W = 168

mu = np.full(len(closes), np.nan)
sd = np.full(len(closes), np.nan)
rv = np.full(len(closes), np.nan)
for t in range(W, len(closes)):
    win = logr[t - W + 1:t + 1]
    mu[t] = win.mean()
    sd[t] = win.std()
    rv[t] = win.std() * np.sqrt(HOURS_YR)


def run(zthr, hold):
    pos = np.zeros(len(closes))
    cur = 0.0
    bars_held = 0
    n_entries = 0
    for t in range(W, len(closes) - 1):
        if cur != 0.0:
            bars_held += 1
            if bars_held >= hold:
                cur = 0.0
        if cur == 0.0 and np.isfinite(sd[t]) and sd[t] > 1e-12:
            z = (logr[t] - mu[t]) / sd[t]
            if abs(z) > zthr:
                size = min(0.95, 0.40 / rv[t]) if rv[t] > 1e-9 else 0.0
                if size > 0:
                    cur = np.sign(z) * size
                    bars_held = 0
                    n_entries += 1
        pos[t] = cur
    rets = np.diff(np.log(closes))
    pnl = pos[:-1] * rets - FEE * np.abs(np.diff(np.concatenate([[0.0], pos[:-1]])))
    ann_ret = pnl.mean() * HOURS_YR
    ann_vol = pnl.std() * np.sqrt(HOURS_YR)
    if ann_vol < 1e-9:
        return None
    sh = (ann_ret - RF) / ann_vol
    deploy = (np.abs(pos) > 1e-9).mean()
    turn = np.abs(np.diff(pos)).sum() / (len(pos) / HOURS_YR)
    return sh, ann_ret / ann_vol, ann_ret, deploy, n_entries, turn


print(f"{'variant':18s} {'rfadj':>7s} {'gross':>7s} {'annret':>8s} {'deploy':>7s} {'entries':>7s} {'turn/yr':>8s}")
for z in (2.0, 2.5):
    for h in (12, 24, 48):
        r = run(z, h)
        tag = f"z={z} hold={h}h"
        if r is None:
            print(tag, "degenerate")
            continue
        sh, gr, ar, dep, ne, tu = r
        print(f"{tag:18s} {sh:7.2f} {gr:7.2f} {ar:8.1%} {dep:7.1%} {ne:7d} {tu:8.0f}")
