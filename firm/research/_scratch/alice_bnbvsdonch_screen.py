"""IS-only screen: vol-scaled Donchian on BNB-PERP (fallback AVAX). IS: 2023-11-01 -> 2025-06-30."""
import sys
import datetime as dt
import numpy as np
from flint.store import FlintStore

MARKET = sys.argv[1] if len(sys.argv) > 1 else "BNB-PERP"
START = int(dt.datetime(2023, 11, 1, tzinfo=dt.timezone.utc).timestamp())
END = int(dt.datetime(2025, 6, 30, tzinfo=dt.timezone.utc).timestamp())

store = FlintStore("data/flint.duckdb")
rows = store.query_candles(MARKET, 3600, START, END)
seen = set()
recs = []
for r in rows:
    if getattr(r, "venue", "pyth") != "pyth":
        continue
    ts = r.timestamp if hasattr(r, "timestamp") else r.ts
    if ts in seen:
        continue
    seen.add(ts)
    recs.append((ts, float(r.close)))
recs.sort()
closes = np.array([c for _, c in recs])
print(MARKET, "bars:", len(closes), "first:", dt.datetime.fromtimestamp(recs[0][0], dt.timezone.utc).date(), "last:", dt.datetime.fromtimestamp(recs[-1][0], dt.timezone.utc).date())

logret = np.diff(np.log(closes))
FEE = 0.0005
TARGET = 0.50
ANN = np.sqrt(24 * 365)

for N in (336, 720):
    for H in (72, 168):
        n = len(closes)
        pos = np.zeros(n - 1)
        i = max(N, 720) + 1
        entries = 0
        while i < n - 1:
            window_hi = closes[i - N:i].max()
            window_lo = closes[i - N:i].min()
            c = closes[i]
            sig = 0
            if c >= window_hi:
                sig = 1
            elif c <= window_lo:
                sig = -1
            if sig != 0:
                rv = logret[i - 720:i].std() * ANN
                size = min(1.0, TARGET / rv) if rv > 0 else 0.0
                end_idx = min(i + H, n - 1)
                pos[i:end_idx] = sig * size
                entries += 1
                i = end_idx
            else:
                i += 1
        pnl = pos * logret
        dpos = np.abs(np.diff(np.append(0, pos)))
        pnl = pnl - dpos * FEE
        mu = pnl.mean() * 24 * 365
        sd = pnl.std() * ANN
        sharpe = (mu - 0.05) / sd if sd > 0 else 0.0
        depl = (pos != 0).mean()
        print(f"N={N} H={H}: net_sharpe(rf5)={sharpe:.2f} gross_ann={mu:.2%} entries={entries} deploy={depl:.1%}")
