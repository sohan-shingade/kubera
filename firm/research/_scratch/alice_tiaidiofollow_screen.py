"""IS-only screen: TIA idio-dislocation continuation vs BTC.
Pre-registered grid: z_thr in {1.5, 2.0} x hold in {48, 96}. IS window only."""
import duckdb
import numpy as np
import datetime as dt

UTC = dt.timezone.utc
def ts(s): return int(dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=UTC).timestamp())

IS_START, IS_END = ts("2023-11-01"), ts("2024-12-31")
L = 168          # idio return horizon (h)
ZW = 720         # z window (h)
FEE = 0.0005     # 5bp per side
con = duckdb.connect("data/flint.duckdb", read_only=True)

def closes(market):
    rows = con.execute(
        "SELECT ts, close FROM candles WHERE market=? AND resolution_s=3600 "
        "AND ts>=? AND ts<=? ORDER BY ts", [market, IS_START, IS_END]).fetchall()
    return dict(rows)

tia = closes("TIA-PERP")
btc = closes("BTC-PERP")
common = sorted(set(tia) & set(btc))
print("aligned hourly bars:", len(common))
t = np.array([tia[k] for k in common])
b = np.array([btc[k] for k in common])

lt, lb = np.log(t), np.log(b)
idio = np.full(len(t), np.nan)
idio[L:] = (lt[L:] - lt[:-L]) - (lb[L:] - lb[:-L])

z = np.full(len(t), np.nan)
for i in range(L + ZW, len(t)):
    w = idio[i - ZW:i]
    mu, sd = np.nanmean(w), np.nanstd(w)
    if sd > 1e-12:
        z[i] = (idio[i] - mu) / sd

ret1 = np.diff(lt)  # next-hour log returns of TIA, ret1[i] = bar i -> i+1

for thr in (1.5, 2.0):
    for hold in (48, 96):
        pnl, ntr, i = [], 0, L + ZW
        pos_hours = 0
        while i < len(t) - hold - 1:
            if not np.isnan(z[i]) and abs(z[i]) > thr:
                sgn = 1.0 if z[i] > 0 else -1.0
                r = sgn * np.sum(ret1[i:i + hold]) - 2 * FEE
                pnl.append((i, r))
                ntr += 1
                pos_hours += hold
                i += hold
            else:
                i += 1
        if ntr == 0:
            print(f"thr={thr} hold={hold}: 0 trades"); continue
        # hourly pnl series for sharpe
        hourly = np.zeros(len(t) - 1)
        for j, r in pnl:
            hourly[j:j + hold] += r / hold
        ann = np.sqrt(24 * 365)
        sh = hourly.mean() / (hourly.std() + 1e-12) * ann
        tot = sum(r for _, r in pnl)
        longs = sum(1 for j, r in pnl if z[j] > 0)
        deploy = pos_hours / len(t)
        print(f"thr={thr} hold={hold}: trades={ntr} (L{longs}/S{ntr-longs}) "
              f"net={tot:+.3f} sharpe~{sh:.2f} deploy={deploy:.0%}")
