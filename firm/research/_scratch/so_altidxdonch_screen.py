"""IS-only prescreen: alt-index Donchian breakout (prereg so_2026-06-11_altidxdonch).

Compounding equity sim, 5bp per-side fees on basket turnover, rf=5% adj.
IS window only: 2023-11-01 .. 2025-03-31.
"""
import duckdb
import numpy as np
from datetime import datetime, timezone

PANEL = ["ARB-PERP", "AVAX-PERP", "BNB-PERP", "DOGE-PERP",
         "LINK-PERP", "SUI-PERP", "TIA-PERP", "XRP-PERP"]
IS_START = int(datetime(2023, 11, 1, tzinfo=timezone.utc).timestamp())
IS_END = int(datetime(2025, 3, 31, tzinfo=timezone.utc).timestamp())
VOL_W = 30
FEE = 0.0005
RF = 0.05

con = duckdb.connect("data/flint.duckdb", read_only=True)

# daily closes per name (aggregate hourly -> last close per UTC day)
closes = {}
for m in PANEL:
    rows = con.execute(
        "SELECT ts//86400 AS d, max(ts) FROM candles WHERE market=? AND resolution_s=3600 "
        "AND ts>=? AND ts<? GROUP BY 1", [m, IS_START, IS_END]).fetchall()
    last_ts = {d: t for d, t in rows}
    px = con.execute(
        "SELECT ts//86400, close FROM candles WHERE market=? AND resolution_s=3600 "
        "AND ts>=? AND ts<?", [m, IS_START, IS_END]).fetchall()
    best = {}
    for d, c in px:
        pass
    # simpler: last close per day via window
    rows = con.execute(
        "SELECT d, close FROM (SELECT ts//86400 AS d, close, row_number() OVER "
        "(PARTITION BY ts//86400 ORDER BY ts DESC) rn FROM candles WHERE market=? "
        "AND resolution_s=3600 AND ts>=? AND ts<?) WHERE rn=1 ORDER BY d",
        [m, IS_START, IS_END]).fetchall()
    closes[m] = dict(rows)

common = sorted(set.intersection(*(set(v.keys()) for v in closes.values())))
P = np.array([[closes[m][d] for d in common] for m in PANEL])  # (8, T)
rets = np.diff(np.log(P), axis=1)  # (8, T-1)
T = rets.shape[1]
print(f"panel days: {T}")

# trailing 30d vol -> inverse-vol weights (shifted: weights for day t use rets up to t-1)
w = np.zeros_like(rets)
for t in range(T):
    lo = max(0, t - VOL_W)
    if t < VOL_W:
        w[:, t] = 1.0
    else:
        v = rets[:, lo:t].std(axis=1)
        v = np.where(v <= 1e-9, 1e-9, v)
        w[:, t] = 1.0 / v
w = w / w.sum(axis=0, keepdims=True)

idx_ret = (w * rets).sum(axis=0)           # index daily log return
idx_lvl = np.cumsum(idx_ret)               # index level (log)

def sim(N, H):
    pos = 0          # -1/0/+1
    bars_in = 0
    eq = 1.0
    eq_path = [1.0]
    pos_frac = 0
    n_trades = 0
    turn = 0.0
    for t in range(N + 1, T):
        # signal uses levels up to t-1 (decide at close t-1, hold ret t)
        hi = idx_lvl[t - N - 1:t - 1].max()
        lo = idx_lvl[t - N - 1:t - 1].min()
        cur = idx_lvl[t - 1]
        new = pos
        if pos != 0:
            bars_in += 1
            if bars_in >= H:
                new = 0
        if cur >= hi:
            new = 1
        elif cur <= lo:
            new = -1
        if new != pos:
            traded = abs(new - pos)  # gross fraction turned over
            eq *= (1 - FEE * traded)
            turn += traded
            n_trades += 1
            if new != 0:
                bars_in = 0
            pos = new
        if pos != 0:
            eq *= float(np.exp(pos * idx_ret[t]))
            pos_frac += 1
        eq_path.append(eq)
    eqa = np.array(eq_path)
    dr = np.diff(np.log(eqa))
    if dr.std() == 0:
        return None
    ann_ret = dr.mean() * 365
    ann_vol = dr.std() * np.sqrt(365)
    sh = (ann_ret - RF) / ann_vol
    dd = (eqa / np.maximum.accumulate(eqa) - 1).min()
    return sh, ann_ret, ann_vol, dd, n_trades, turn * 365 / T, pos_frac / T

print(f"{'N':>3} {'H':>3} {'rfadjSh':>8} {'annret':>7} {'annvol':>7} {'maxdd':>7} {'switches':>8} {'turn/yr':>8} {'deploy':>7}")
for N in (5, 7, 10):
    for H in (2, 3):
        r = sim(N, H)
        if r:
            print(f"{N:>3} {H:>3} {r[0]:>8.2f} {r[1]:>7.2f} {r[2]:>7.2f} {r[3]:>7.1%} {r[4]:>8} {r[5]:>8.1f} {r[6]:>7.1%}")
