"""IS-only screen: BTC volume-conditioned 24h autocorrelation.

Pre-registered grid (see alice_2026-06-11_btcvolcond_prereg.md):
r in {1.0,1.5,2.0} x hold in {12,24} two-leg, + fade-only/follow-only ablation.
IS window: 2025-10-27 .. 2026-01-31. OOS NOT touched here.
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
hl = con.execute(
    "SELECT ts, volume FROM candles WHERE market='BTC-PERP' AND resolution_s=3600 "
    "AND venue='hyperliquid' AND ts BETWEEN ? AND ? ORDER BY ts", [TS0, TS1]
).fetchall()

hlv = dict(hl)
ts = np.array([t for t, _ in pyth])
close = np.array([c for _, c in pyth])
vol = np.array([hlv.get(t, np.nan) for t, _ in pyth])
print(f"pyth bars {len(pyth)}, hl matched {np.isfinite(vol).sum()}")

n = len(close)
ret24 = np.full(n, np.nan)
ret24[24:] = close[24:] / close[:-24] - 1.0
vol24 = np.full(n, np.nan)
cs = np.nancumsum(vol)
vol24[24:] = cs[24:] - cs[:-24]
logv = np.where(vol24 > 0, np.log(np.maximum(vol24, 1e-9)), np.nan)

W = 168
zret = np.full(n, np.nan)
zvol = np.full(n, np.nan)
for i in range(24 + W, n):
    r = ret24[i - W:i]
    v = logv[i - W:i]
    if np.isfinite(r).all() and r.std() > 1e-12:
        zret[i] = (ret24[i] - r.mean()) / r.std()
    if np.isfinite(v).all() and v.std() > 1e-12:
        zvol[i] = (logv[i] - v.mean()) / v.std()

FEE = 0.0005  # 5bp per side
RF = 0.05

def run(rt, hold, legs):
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
        if pos == 0.0 and np.isfinite(zret[i]) and np.isfinite(zvol[i]) and abs(zret[i]) >= rt:
            if "fade" in legs and zvol[i] >= 1.0:
                pos = -math.copysign(1.0, zret[i])
            elif "follow" in legs and zvol[i] <= 0.0:
                pos = math.copysign(1.0, zret[i])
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
    sharpe_net = (mu * 24 * 365 - RF) / (sd * ann)
    return dict(sharpe=round(sharpe_net, 3), gross=round(mu * 24 * 365 / (sd * ann), 3),
                trades=trades, depl=round(deployed / max(1, n - 24 - W), 2),
                totret=round(live.sum() * 100, 1))

best = None
for rt in (1.0, 1.5, 2.0):
    for hold in (12, 24):
        r = run(rt, hold, ("fade", "follow"))
        print(f"two-leg r={rt} h={hold}: {r}")
        if r and (best is None or r["sharpe"] > best[0]["sharpe"]):
            best = (r, rt, hold)

if best:
    _, rt, hold = best
    print(f"\nIS-best two-leg: r={rt} h={hold} -> ablations:")
    print("fade-only  :", run(rt, hold, ("fade",)))
    print("follow-only:", run(rt, hold, ("follow",)))
