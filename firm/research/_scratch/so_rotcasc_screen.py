"""IS-only gross pre-screen for rotation-cascade xsect tilt.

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

px = {m: daily_closes(m) for m in ALTS + ["BTC-PERP", "ETH-PERP"]}
days = sorted(set(px["BTC-PERP"]) & set(px["ETH-PERP"]))

def ret_series(m):
    out = {}
    dc = px[m]
    ds = sorted(dc)
    for a, b in zip(ds, ds[1:]):
        if b - a == 1 and dc[a] > 0:
            out[b] = np.log(dc[b] / dc[a])
    return out

rets = {m: ret_series(m) for m in px}
rot = {d: rets["ETH-PERP"][d] - rets["BTC-PERP"][d]
       for d in rets["ETH-PERP"] if d in rets["BTC-PERP"]}

def run(beta_w, mom_w, K, rebal_d, gated=True):
    rot_days = sorted(rot)
    pnl = []
    pos = {}           # market -> +1/-1
    next_reb = None
    for i, d in enumerate(rot_days):
        # mark pnl of yesterday's book
        day_pnl = 0.0
        n = max(1, len(pos))
        for m, s in pos.items():
            r = rets[m].get(d)
            if r is not None:
                day_pnl += s * r / n
        pnl.append(day_pnl)
        if next_reb is not None and d < next_reb:
            continue
        if i < beta_w + 1 or i < mom_w + 1:
            continue
        win = rot_days[i - beta_w:i]
        f = np.array([rot[x] for x in win])
        vf = f.var()
        if vf <= 0:
            continue
        betas = {}
        for m in ALTS:
            rs = rets[m]
            pair = [(rs[x], rot[x]) for x in win if x in rs]
            if len(pair) < int(beta_w * 0.9):
                continue
            a = np.array(pair)
            betas[m] = np.cov(a[:,0], a[:,1])[0,1] / a[:,1].var()
        if len(betas) < 8:
            continue
        mom = sum(rot[x] for x in rot_days[i - mom_w:i])
        sign = (1 if mom > 0 else -1) if gated else 1
        order = sorted(betas, key=betas.get)
        pos = {}
        for m in order[-K:]:
            pos[m] = sign
        for m in order[:K]:
            pos[m] = -sign
        next_reb = d + rebal_d
    p = np.array(pnl)
    p = p[np.abs(p) > 0] if p.size else p
    if p.size < 100:
        return None
    return p.mean() / p.std() * np.sqrt(365), p.size

print("variant, gross Sharpe, ndays")
print("V1 b90 m21 K3 rb3 :", run(90, 21, 3, 3))
print("V2 b90 m14 K3 rb3 :", run(90, 14, 3, 3))
print("V3 b90 m42 K3 rb3 :", run(90, 42, 3, 3))
print("V6 ungated        :", run(90, 21, 3, 3, gated=False))
