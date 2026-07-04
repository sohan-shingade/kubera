"""IS-only screen: BTC signed-volume flow imbalance (prereg #2).

Grid: follow |zimb|>=e, e in {1.5,2.0} x hold in {24,48}; then divergence
gates (|zret24|<=0.5, <=1.0) and fade ablation at IS-best.
IS window: 2025-10-27 .. 2026-01-31. OOS NOT touched.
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
hl = dict(con.execute(
    "SELECT ts, volume FROM candles WHERE market='BTC-PERP' AND resolution_s=3600 "
    "AND venue='hyperliquid' AND ts BETWEEN ? AND ? ORDER BY ts", [TS0, TS1]
).fetchall())

ts = np.array([t for t, _ in pyth])
close = np.array([c for _, c in pyth])
vol = np.array([hl.get(t, np.nan) for t, _ in pyth])
n = len(close)
print(f"pyth bars {n}, hl matched {np.isfinite(vol).sum()}")

ret1 = np.full(n, np.nan)
ret1[1:] = np.sign(close[1:] - close[:-1])
sflow = vol * ret1
aflow = np.abs(sflow)

flow24 = np.full(n, np.nan)
norm24 = np.full(n, np.nan)
csf = np.nancumsum(sflow)
caf = np.nancumsum(aflow)
flow24[24:] = csf[24:] - csf[:-24]
norm24[24:] = caf[24:] - caf[:-24]
imb = np.where(norm24 > 0, flow24 / norm24, np.nan)

ret24 = np.full(n, np.nan)
ret24[24:] = close[24:] / close[:-24] - 1.0

W = 168
zimb = np.full(n, np.nan)
zret = np.full(n, np.nan)
for i in range(24 + W, n):
    a = imb[i - W:i]
    r = ret24[i - W:i]
    if np.isfinite(a).all() and a.std() > 1e-12:
        zimb[i] = (imb[i] - a.mean()) / a.std()
    if np.isfinite(r).all() and r.std() > 1e-12:
        zret[i] = (ret24[i] - r.mean()) / r.std()

FEE = 0.0005
RF = 0.05

def run(e, hold, mode="follow", div_gate=None):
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
        if pos == 0.0 and np.isfinite(zimb[i]) and abs(zimb[i]) >= e:
            ok = True
            if div_gate is not None:
                ok = np.isfinite(zret[i]) and abs(zret[i]) <= div_gate
            if ok:
                d = math.copysign(1.0, zimb[i])
                pos = d if mode == "follow" else -d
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
for e in (1.5, 2.0):
    for hold in (24, 48):
        r = run(e, hold)
        print(f"follow e={e} h={hold}: {r}")
        if r and (best is None or r["net"] > best[0]["net"]):
            best = (r, e, hold)

_, e, hold = best
print(f"\nIS-best follow: e={e} h={hold}")
print("divergence |zret|<=0.5:", run(e, hold, div_gate=0.5))
print("divergence |zret|<=1.0:", run(e, hold, div_gate=1.0))
print("fade ablation        :", run(e, hold, mode="fade"))
