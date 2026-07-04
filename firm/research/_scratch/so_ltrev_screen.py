"""IS-only gross pre-screen for long-horizon xsect reversal (prereg #2).

Constant-notional, no fees/funding — kill-filter only. IS: 2023-11-01..2025-05-31.
"""
import duckdb
import numpy as np
import datetime as dt

ALTS = ["ARB-PERP","AVAX-PERP","BNB-PERP","BONK-PERP","DOGE-PERP","INJ-PERP",
        "JUP-PERP","LINK-PERP","OP-PERP","PYTH-PERP","RENDER-PERP","SEI-PERP",
        "SUI-PERP","TIA-PERP","WIF-PERP","XRP-PERP"]

IS_START = int(dt.datetime(2023,11,1,tzinfo=dt.timezone.utc).timestamp())
IS_END   = int(dt.datetime(2025,5,31,tzinfo=dt.timezone.utc).timestamp())

con = duckdb.connect("data/flint.duckdb", read_only=True)

def daily_closes(market):
    rows = con.execute(
        "SELECT ts//86400 d, median(close) c FROM candles "
        "WHERE market=? AND resolution_s=3600 AND ts>=? AND ts<? GROUP BY 1 ORDER BY 1",
        [market, IS_START, IS_END]).fetchall()
    return {d: c for d, c in rows}

px = {m: daily_closes(m) for m in ALTS}

def ret_series(m):
    out = {}
    dc = px[m]
    ds = sorted(dc)
    for a, b in zip(ds, ds[1:]):
        if b - a == 1 and dc[a] > 0:
            out[b] = np.log(dc[b] / dc[a])
    return out

rets = {m: ret_series(m) for m in ALTS}
all_days = sorted(set().union(*[set(r) for r in rets.values()]))

def run(far, near, K, rebal_d, volnorm=False):
    pnl, pos, next_reb = [], {}, None
    for i, d in enumerate(all_days):
        day_pnl, n = 0.0, max(1, len(pos))
        for m, s in pos.items():
            r = rets[m].get(d)
            if r is not None:
                day_pnl += s * r / n
        pnl.append(day_pnl)
        if next_reb is not None and d < next_reb:
            continue
        if i < far + 1:
            continue
        win = all_days[i - far: i - near]
        scores = {}
        for m in ALTS:
            rs = rets[m]
            vals = [rs[x] for x in win if x in rs]
            if len(vals) < int(len(win) * 0.9):
                continue
            sc = float(np.sum(vals))
            if volnorm:
                v90 = [rs[x] for x in all_days[i-90:i] if x in rs]
                sd = np.std(v90) if len(v90) > 60 else None
                if not sd:
                    continue
                sc /= sd
            scores[m] = sc
        if len(scores) < 8:
            continue
        order = sorted(scores, key=scores.get)
        pos = {m: 1 for m in order[:K]}          # long worst losers
        pos.update({m: -1 for m in order[-K:]})  # short best winners
        next_reb = d + rebal_d
    p = np.array(pnl)
    p = p[np.abs(p) > 0]
    if p.size < 150:
        return None
    return round(p.mean()/p.std()*np.sqrt(365), 3), p.size

print("V1 [-180,-30) K3 rb7 :", run(180, 30, 3, 7))
print("V2 [-120,-30) K3 rb7 :", run(120, 30, 3, 7))
print("V3 [-180,-60) K3 rb7 :", run(180, 60, 3, 7))
