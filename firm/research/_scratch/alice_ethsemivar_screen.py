"""IS-only screen for ETH signed-semivariance continuation. Window: 2023-11-01 -> 2025-01-31."""
import datetime as dt
import numpy as np
from flint.store import FlintStore

START = int(dt.datetime(2023, 11, 1, tzinfo=dt.timezone.utc).timestamp())
END = int(dt.datetime(2025, 1, 31, tzinfo=dt.timezone.utc).timestamp())

store = FlintStore("data/flint.duckdb")
rows = store.query_candles("ETH-PERP", 3600, START, END)
# dedupe by venue if attr present
seen = set()
closes, tss = [], []
for r in rows:
    v = getattr(r, "venue", "pyth")
    if v != "pyth":
        continue
    ts = r.timestamp if hasattr(r, "timestamp") else r.ts
    if ts in seen:
        continue
    seen.add(ts)
    tss.append(ts)
    closes.append(float(r.close))
order = np.argsort(tss)
closes = np.array(closes)[order]
print("bars:", len(closes))

logret = np.diff(np.log(closes))
FEE = 0.0005  # 5bp taker per side

for W in (48, 72):
    # rolling rsv share and rolling return
    n = len(logret)
    for T in (0.60, 0.65):
        for H in (24, 48):
            pos = np.zeros(n)
            i = W
            entries = 0
            while i < n - H:
                w = logret[i - W:i]
                tot = np.sum(w ** 2)
                if tot <= 0:
                    i += 1
                    continue
                dshare = np.sum(w[w < 0] ** 2) / tot
                retw = np.sum(w)
                sig = 0
                if dshare > T and retw < 0:
                    sig = -1
                elif dshare < 1 - T and retw > 0:
                    sig = 1
                if sig != 0:
                    pos[i:i + H] = sig
                    entries += 1
                    i += H
                else:
                    i += 1
            pnl = pos[:-1] * logret[1:] if False else pos * np.append(logret[1:], 0)
            # fee: charged on position changes
            dpos = np.abs(np.diff(np.append(0, pos)))
            pnl = pnl - dpos * FEE
            ann = np.sqrt(24 * 365)
            mu = pnl.mean() * 24 * 365
            sd = pnl.std() * ann
            sharpe = (mu - 0.05) / sd if sd > 0 else 0.0
            depl = (pos != 0).mean()
            print(f"W={W} T={T} H={H}: net_sharpe(rf5)={sharpe:.2f} gross_ann={mu:.2%} entries={entries} deploy={depl:.1%}")
