"""IS-only screen: TIA funding-extreme fade. Prereg: so_2026-06-11_tiafundfade_prereg.md
IS = 2023-11-01 -> 2025-01-06 (first half of frozen window). 6 variants, no peeking at OOS."""
import duckdb, math
import numpy as np
from datetime import datetime, timezone

con = duckdb.connect('data/flint.duckdb', read_only=True)
T0 = int(datetime(2023, 11, 1, tzinfo=timezone.utc).timestamp())
T1 = int(datetime(2025, 1, 6, tzinfo=timezone.utc).timestamp())

cand = con.execute(
    "SELECT ts, close FROM candles WHERE market='TIA-PERP' AND resolution_s=3600 "
    "AND ts>=? AND ts<? ORDER BY ts", [T0, T1]).fetchall()
fund = con.execute(
    "SELECT ts, rate_hourly FROM venue_funding_rates WHERE market='TIA-PERP' AND venue='hyperliquid' "
    "AND ts>=? AND ts<? ORDER BY ts", [T0, T1]).fetchall()

cts = np.array([r[0] for r in cand]); px = np.array([float(r[1]) for r in cand])
fmap = {r[0]: float(r[1]) for r in fund}
fr = np.array([fmap.get(int(t), np.nan) for t in cts])
print("bars", len(cts), "funding nan", int(np.isnan(fr).sum()))

LB = 168
FEE = 0.0005   # 5bp taker per side
ANN = math.sqrt(24 * 365)
RF = 0.05

for z_thr in (1.5, 2.0, 2.5):
    for hold in (24, 48):
        n = len(cts)
        pnl = np.zeros(n)          # per-bar pnl, zero when flat
        pos = 0; exit_t = 0; trades = 0; in_mkt = 0
        for i in range(LB, n - 1):
            w = fr[i - LB:i]
            if np.isnan(w).any() or np.isnan(fr[i]):
                continue
            mu, sd = w.mean(), w.std()
            if sd <= 0:
                continue
            z = (fr[i] - mu) / sd
            if pos == 0:
                if z > z_thr:
                    pos = -1; exit_t = i + hold; trades += 1; pnl[i] -= FEE
                elif z < -z_thr:
                    pos = 1; exit_t = i + hold; trades += 1; pnl[i] -= FEE
            if pos != 0:
                r = math.log(px[i + 1] / px[i])
                f = fr[i + 1] if not np.isnan(fr[i + 1]) else 0.0
                pnl[i] += pos * r - pos * f   # short receives positive funding
                in_mkt += 1
                if i >= exit_t:
                    pos = 0; pnl[i] -= FEE
        s = pnl[LB:]
        vol = s.std() * ANN
        ret = s.mean() * 24 * 365
        sh = (ret - RF) / vol if vol > 0 else float('nan')
        gross = ret / vol if vol > 0 else float('nan')
        tpy = trades / (len(s) / (24 * 365))
        print(f"z={z_thr} hold={hold}: trades={trades} ({tpy:.0f}/yr) "
              f"annret={ret:.1%} vol={vol:.1%} gross_sh={gross:.2f} rfadj_sh={sh:.2f} "
              f"deploy={in_mkt/len(s):.0%}")
