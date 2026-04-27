"""Sweep around the funding-slope momentum regime; lock 5 variants."""
import shutil, tempfile, os
import numpy as np
import duckdb
from datetime import datetime, timezone

src = 'data/flint.duckdb'
fd, snap = tempfile.mkstemp(suffix='.duckdb')
os.close(fd)
shutil.copy2(src, snap)

is_start = int(datetime(2023, 11, 1, tzinfo=timezone.utc).timestamp())
is_end   = int(datetime(2025, 4, 30, tzinfo=timezone.utc).timestamp())

conn = duckdb.connect(snap)
sol = conn.execute(
    "SELECT ts, close FROM candles WHERE market='SOL-PERP' AND resolution_s=3600 AND ts BETWEEN ? AND ? ORDER BY ts",
    [is_start, is_end]).fetchall()
fund = conn.execute(
    "SELECT ts, rate_hourly FROM venue_funding_rates WHERE venue='hyperliquid' AND market='SOL-PERP' AND ts BETWEEN ? AND ? ORDER BY ts",
    [is_start, is_end]).fetchall()
conn.close()
os.unlink(snap)

sol_d = {t: c for t, c in sol}; fund_d = {t: r for t, r in fund}
common = sorted(set(sol_d) & set(fund_d))
sol_arr = np.array([sol_d[t] for t in common])
f_arr = np.array([fund_d[t] for t in common])
sol_r = np.diff(np.log(sol_arr))

def alpha_for_halflife(h): return 1 - 2**(-1.0 / h)
def ema(x, alpha):
    o = np.zeros_like(x); o[0] = x[0]
    for i in range(1, len(x)): o[i] = alpha * x[i] + (1 - alpha) * o[i-1]
    return o

def evaluate(short_hl, long_hl, zlb, ez, hold_h, momentum=True, fee=0.0005):
    """fee per leg; round trip = 2*fee = 0.001"""
    es = ema(f_arr, alpha_for_halflife(short_hl))
    el = ema(f_arr, alpha_for_halflife(long_hl))
    sl = es - el
    n = len(sl)
    pnl = np.zeros(n)
    trades = 0; cooldown = 0
    for i in range(zlb, n - hold_h - 1):
        win = sl[i - zlb:i]
        mu = win.mean(); sd = win.std()
        if sd < 1e-12: continue
        z = (sl[i] - mu) / sd
        if abs(z) >= ez and cooldown <= 0:
            sign = (1.0 if z > 0 else -1.0) if momentum else (-1.0 if z > 0 else 1.0)
            ret = sign * sol_r[i: i + hold_h].sum() if i + hold_h <= len(sol_r) else 0
            pnl[i] = ret - 2 * fee
            trades += 1
            cooldown = hold_h
        cooldown -= 1
    if trades < 5: return None
    bar_ret = np.zeros(n)
    for k in range(n):
        if pnl[k] != 0:
            for j in range(hold_h):
                if k+j < n: bar_ret[k+j] += pnl[k] / hold_h
    valid = bar_ret[zlb:]
    mu_b = valid.mean(); sd_b = valid.std()
    sh = mu_b / sd_b * np.sqrt(24 * 365.25) if sd_b > 0 else 0
    ann_vol = sd_b * np.sqrt(24 * 365.25)
    rf_adj = sh - 0.05 / ann_vol if ann_vol > 0 else sh
    return dict(trades=trades, deploy=trades*hold_h/n, sh=sh, rf_adj=rf_adj, totPnL=pnl.sum())

# Sweep neighborhoods around (24h short, 168h long, zlb=168, z=1.5, hold=24h, momentum)
print("Param sweep around (sh=24, lh=168, zlb=168, z=1.5, hold=24, MOMENTUM):")
for sh_hl in (12, 24, 48):
    for lh_hl in (96, 168, 336):
        if sh_hl >= lh_hl: continue
        for zlb in (96, 168, 336):
            for ez in (1.0, 1.5, 2.0):
                for hold in (12, 24, 36, 48):
                    r = evaluate(sh_hl, lh_hl, zlb, ez, hold, momentum=True)
                    if r and r['rf_adj'] >= 0.5:
                        print(f"  sh={sh_hl:>2} lh={lh_hl:>3} zlb={zlb:>3} z={ez} hold={hold:>2}h "
                              f"trades={r['trades']:>3} deploy={r['deploy']:.2%} "
                              f"sh={r['sh']:.2f} rf_adj={r['rf_adj']:.2f} totPnL={r['totPnL']:.3f}")
