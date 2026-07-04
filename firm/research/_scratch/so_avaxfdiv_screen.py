"""IS-only screen: AVAX funding-price divergence continuation.
Pre-registered grid: zthr in {1.0,1.5} x H in {24,48,72}. IS = 2023-11-01 -> 2025-01-01.
"""
import duckdb
import numpy as np
from datetime import datetime, timezone

def ts(s):
    return int(datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())

IS_START, IS_END = ts("2023-11-01"), ts("2025-01-01")

con = duckdb.connect("data/flint.duckdb", read_only=True)
cand = con.execute(
    "SELECT ts, close FROM candles WHERE market='AVAX-PERP' AND resolution_s=3600 "
    "AND ts>=? AND ts<? ORDER BY ts", [IS_START, IS_END]).fetchall()
fund = con.execute(
    "SELECT ts, rate_hourly FROM venue_funding_rates WHERE venue='hyperliquid' AND market='AVAX-PERP' "
    "AND ts>=? AND ts<? ORDER BY ts", [IS_START, IS_END]).fetchall()

c_ts = np.array([r[0] for r in cand], dtype=np.int64)
close = np.array([r[1] for r in cand], dtype=float)
f_map = {r[0]: r[1] for r in fund}
# align funding to candle ts (carry last known)
frate = np.zeros(len(c_ts))
last = 0.0
for i, t in enumerate(c_ts):
    last = f_map.get(t, last)
    frate[i] = last
print(f"candles={len(close)} funding_rows={len(fund)}")

logp = np.log(close)
r1 = np.diff(logp, prepend=logp[0])
N = len(close)

# rolling 30d (720h) hourly sigma
W = 720
sig = np.full(N, np.nan)
for i in range(W, N):
    sig[i] = r1[i-W+1:i+1].std()
zret = np.full(N, np.nan)
for i in range(48, N):
    if sig[i] and not np.isnan(sig[i]) and sig[i] > 0:
        zret[i] = (logp[i] - logp[i-48]) / (sig[i] * np.sqrt(48))

# funding z: 24h mean vs trailing 168h mean/sigma
f24 = np.full(N, np.nan)
fz = np.full(N, np.nan)
for i in range(168+24, N):
    cur = frate[i-23:i+1].mean()
    trail = frate[i-167:i+1]
    m, s = trail.mean(), trail.std()
    f24[i] = cur
    fz[i] = (cur - m) / s if s > 1e-12 else 0.0

FEE = 0.0005  # 5bp per side
HRS_YR = 24 * 365.25

def run(zthr, H):
    pos = 0; exit_at = -1
    strat_r = np.zeros(N)
    trades = 0
    pos_series = np.zeros(N)
    for i in range(W, N-1):
        if pos != 0 and i >= exit_at:
            strat_r[i+1] -= FEE
            pos = 0
        if pos == 0 and not np.isnan(zret[i]) and not np.isnan(fz[i]):
            if zret[i] >= zthr and fz[i] <= 0:
                pos = 1; exit_at = i + H; trades += 1; strat_r[i+1] -= FEE
            elif zret[i] <= -zthr and fz[i] >= 0:
                pos = -1; exit_at = i + H; trades += 1; strat_r[i+1] -= FEE
        strat_r[i+1] += pos * r1[i+1]
        pos_series[i] = pos
    mu = strat_r.mean() * HRS_YR
    vol = strat_r.std() * np.sqrt(HRS_YR)
    ir = mu / vol if vol > 0 else 0.0
    rfadj = (mu - 0.05) / vol if vol > 0 else 0.0
    nz = (pos_series != 0).mean()
    yrs = N / HRS_YR
    tstat = ir * np.sqrt(yrs)
    return ir, rfadj, trades, nz, tstat

print(f"{'zthr':>5} {'H':>3} {'IR':>7} {'rfadj':>7} {'trades':>6} {'deploy':>7} {'t':>6}")
for zthr in (1.0, 1.5):
    for H in (24, 48, 72):
        ir, rfadj, tr, nz, t = run(zthr, H)
        print(f"{zthr:>5} {H:>3} {ir:>7.2f} {rfadj:>7.2f} {tr:>6} {nz:>7.1%} {t:>6.2f}")
