"""IS-only screen: alt-complex 12h excess fade.
Pre-registered grid: zthr in {1.5,2.0} x H in {12,24}. IS = 2023-11-01 -> 2025-01-01.
8 names, EW factor, 168h z-window, max 4 concurrent, equal-dollar equity/4.
"""
import duckdb
import numpy as np
from datetime import datetime, timezone

NAMES = ["ARB-PERP","AVAX-PERP","BNB-PERP","DOGE-PERP","LINK-PERP","SUI-PERP","TIA-PERP","XRP-PERP"]

def ts(s):
    return int(datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())

IS_START, IS_END = ts("2023-11-01"), ts("2025-01-01")

con = duckdb.connect("data/flint.duckdb", read_only=True)
# common hourly grid
series = {}
for m in NAMES:
    rows = con.execute(
        "SELECT ts, close FROM candles WHERE market=? AND resolution_s=3600 AND ts>=? AND ts<? ORDER BY ts",
        [m, IS_START, IS_END]).fetchall()
    series[m] = dict(rows)
all_ts = sorted(set.intersection(*[set(v.keys()) for v in series.values()]))
print("aligned hourly bars:", len(all_ts))
P = np.array([[series[m][t] for m in NAMES] for t in all_ts])  # T x 8
T, M = P.shape
logp = np.log(P)
r1 = np.diff(logp, axis=0, prepend=logp[:1])

R12 = np.full((T, M), np.nan)
R12[12:] = logp[12:] - logp[:-12]
factor = R12.mean(axis=1, keepdims=True)
excess = R12 - factor  # T x M

ZW = 168
Z = np.full((T, M), np.nan)
for i in range(12 + ZW, T):
    win = excess[i-ZW+1:i+1]
    mu = win.mean(axis=0); sd = win.std(axis=0)
    Z[i] = np.where(sd > 1e-12, (excess[i] - mu) / sd, 0.0)

FEE = 0.0005
HRS_YR = 24 * 365.25
MAXPOS = 4

def run(zthr, H):
    pos = np.zeros(M)         # -1/0/+1 per name
    exit_at = np.full(M, -1)
    strat_r = np.zeros(T)
    trades = 0
    deployed = 0
    for i in range(12 + ZW, T - 1):
        # exits
        for j in range(M):
            if pos[j] != 0 and i >= exit_at[j]:
                strat_r[i+1] -= FEE / MAXPOS
                pos[j] = 0
        # entries
        nopen = int(np.count_nonzero(pos))
        if nopen < MAXPOS:
            cands = [(abs(Z[i, j]), j) for j in range(M)
                     if pos[j] == 0 and not np.isnan(Z[i, j]) and abs(Z[i, j]) >= zthr]
            cands.sort(reverse=True)
            for _, j in cands[:MAXPOS - nopen]:
                pos[j] = -1 if Z[i, j] > 0 else 1
                exit_at[j] = i + H
                trades += 1
                strat_r[i+1] -= FEE / MAXPOS
        # pnl: each slot is equity/MAXPOS notional
        strat_r[i+1] += (pos * r1[i+1]).sum() / MAXPOS
        if np.count_nonzero(pos):
            deployed += 1
    mu = strat_r.mean() * HRS_YR
    vol = strat_r.std() * np.sqrt(HRS_YR)
    ir = mu / vol if vol > 0 else 0.0
    rfadj = (mu - 0.05) / vol if vol > 0 else 0.0
    yrs = T / HRS_YR
    return ir, rfadj, trades, deployed / T, ir * np.sqrt(yrs)

print(f"{'zthr':>5} {'H':>3} {'IR':>7} {'rfadj':>7} {'trades':>6} {'deploy':>7} {'t':>6}")
for zthr in (1.5, 2.0):
    for H in (12, 24):
        ir, rfadj, tr, dep, t = run(zthr, H)
        print(f"{zthr:>5} {H:>3} {ir:>7.2f} {rfadj:>7.2f} {tr:>6} {dep:>7.1%} {t:>6.2f}")
