"""IS-only screen: BTC cross-venue volume composition (prereg #3).

Grid: t in {1.0,1.5,2.0} x hold in {24,48} two-leg (pro follow / retail fade),
+ leg ablations at IS-best. IS: 2025-10-27 .. 2026-01-31. OOS NOT touched.
"""
import duckdb
import math
import numpy as np
from datetime import datetime, timezone

TS0 = int(datetime(2025, 10, 27, tzinfo=timezone.utc).timestamp())
TS1 = int(datetime(2026, 1, 31, 23, tzinfo=timezone.utc).timestamp())

con = duckdb.connect("data/flint.duckdb", read_only=True)
pyth = con.execute(
    "SELECT ts, close FROM candles WHERE market='BTC-PERP' AND resolution_s=3600 "
    "AND venue='pyth' AND ts BETWEEN ? AND ? ORDER BY ts", [TS0, TS1]
).fetchall()
vmap = {}
for v in ("hyperliquid", "okx", "gate"):
    vmap[v] = dict(con.execute(
        "SELECT ts, volume FROM candles WHERE market='BTC-PERP' AND resolution_s=3600 "
        "AND venue=? AND ts BETWEEN ? AND ? ORDER BY ts", [v, TS0, TS1]
    ).fetchall())

ts = np.array([t for t, _ in pyth])
close = np.array([c for _, c in pyth])
n = len(close)
hlv = np.array([vmap["hyperliquid"].get(t, np.nan) for t, _ in pyth])
okv = np.array([vmap["okx"].get(t, np.nan) for t, _ in pyth])
gtv = np.array([vmap["gate"].get(t, np.nan) for t, _ in pyth])
print(f"bars {n}, matched hl/ok/gt:",
      np.isfinite(hlv).sum(), np.isfinite(okv).sum(), np.isfinite(gtv).sum())
# sanity: relative magnitudes (units may differ per venue)
print("median hourly vol hl/ok/gt:", np.nanmedian(hlv), np.nanmedian(okv), np.nanmedian(gtv))

def roll24(x):
    out = np.full(n, np.nan)
    c = np.nancumsum(x)
    out[24:] = c[24:] - c[:-24]
    return out

hl24, ok24, gt24 = roll24(hlv), roll24(okv), roll24(gtv)
tot = hl24 + ok24 + gt24
share = np.where(tot > 0, hl24 / tot, np.nan)

ret24 = np.full(n, np.nan)
ret24[24:] = close[24:] / close[:-24] - 1.0

W = 168
zsh = np.full(n, np.nan)
for i in range(24 + W, n):
    a = share[i - W:i]
    if np.isfinite(a).all() and a.std() > 1e-12:
        zsh[i] = (share[i] - a.mean()) / a.std()

FEE = 0.0005
RF = 0.05

def run(t, hold, legs=("pro", "retail")):
    pos = 0.0
    bars_in = 0
    pnl = np.zeros(n)
    trades = 0
    deployed = 0
    for i in range(24 + W, n - 1):
        if pos != 0.0:
            bars_in += 1
            if bars_in >= hold:
                pnl[i] -= FEE
                pos = 0.0
                bars_in = 0
        if pos == 0.0 and np.isfinite(zsh[i]) and np.isfinite(ret24[i]) and ret24[i] != 0:
            d = math.copysign(1.0, ret24[i])
            if "pro" in legs and zsh[i] >= t:
                pos = d
            elif "retail" in legs and zsh[i] <= -t:
                pos = -d
            if pos != 0.0:
                pnl[i] -= FEE
                trades += 1
                bars_in = 0
        if pos != 0.0:
            deployed += 1
            pnl[i + 1] += pos * (close[i + 1] / close[i] - 1.0)
    live = pnl[24 + W:]
    mu, sd = live.mean(), live.std()
    if sd < 1e-12:
        return None
    ann = math.sqrt(24 * 365)
    return dict(net=round(float((mu * 24 * 365 - RF) / (sd * ann)), 3),
                gross=round(float(mu * 24 * 365 / (sd * ann)), 3),
                trades=trades, depl=round(deployed / max(1, n - 24 - W), 2),
                totret=round(float(live.sum() * 100), 1))

best = None
for t in (1.0, 1.5, 2.0):
    for hold in (24, 48):
        r = run(t, hold)
        print(f"two-leg t={t} h={hold}: {r}")
        if r and (best is None or r["net"] > best[0]["net"]):
            best = (r, t, hold)

_, t, hold = best
print(f"\nIS-best two-leg: t={t} h={hold}")
print("pro-only   :", run(t, hold, legs=("pro",)))
print("retail-only:", run(t, hold, legs=("retail",)))
