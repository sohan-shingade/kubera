"""IS-only screen of the 6 pre-registered TIA Donchian variants.

Pre-registered: N in {168,336,504} x {vol-scaled, fixed}. IS 2023-11-01 ->
2025-03-31. Long on N-high close break, short on N-low close break, exit on
mid-channel cross. Fees 5bp per side, rf=5% adjustment.
"""
import datetime
import numpy as np
from flint.store import FlintStore

IS_START = int(datetime.datetime(2023, 11, 1, tzinfo=datetime.timezone.utc).timestamp())
IS_END = int(datetime.datetime(2025, 3, 31, 23, tzinfo=datetime.timezone.utc).timestamp())

store = FlintStore("data/flint.duckdb")
rows = store.query_candles("TIA-PERP", 3600, IS_START, IS_END)
closes = np.array([r["close"] if isinstance(r, dict) else r.close for r in rows], dtype=float)
ts = np.array([r["ts"] if isinstance(r, dict) else r.ts for r in rows], dtype=np.int64)
print("IS bars:", len(closes), datetime.datetime.utcfromtimestamp(int(ts[0])), "->",
      datetime.datetime.utcfromtimestamp(int(ts[-1])))

rets = np.diff(np.log(closes))  # ret[t] = log(c[t+1]/c[t])
HOURS_YR = 8760.0
FEE = 0.0005
RF = 0.05

logr = np.concatenate([[0.0], rets])
rv_ann = np.full(len(closes), np.nan)
for t in range(168, len(closes)):
    rv_ann[t] = np.std(logr[t - 167:t + 1]) * np.sqrt(HOURS_YR)


def run(N, volscale):
    pos = np.zeros(len(closes))
    cur = 0.0
    for t in range(N, len(closes) - 1):
        c = closes[t]
        hi = closes[t - N:t].max()
        lo = closes[t - N:t].min()
        mid = 0.5 * (hi + lo)
        if cur == 0.0:
            if c >= hi:
                cur = 1.0
            elif c <= lo:
                cur = -1.0
        else:
            if (cur > 0 and c < mid) or (cur < 0 and c > mid):
                cur = 0.0
                if c >= hi:
                    cur = 1.0
                elif c <= lo:
                    cur = -1.0
        size = 1.0
        if volscale and cur != 0.0:
            rv = rv_ann[t]
            size = min(1.0, 0.40 / rv) if np.isfinite(rv) and rv > 1e-9 else 0.0
        pos[t] = cur * size
    pnl = pos[:-1] * rets - FEE * np.abs(np.diff(np.concatenate([[0.0], pos[:-1]])))
    ann_ret = pnl.mean() * HOURS_YR
    ann_vol = pnl.std() * np.sqrt(HOURS_YR)
    if ann_vol < 1e-9:
        return None
    sh = (ann_ret - RF) / ann_vol
    gross = ann_ret / ann_vol
    deploy = (np.abs(pos) > 1e-9).mean()
    flips = np.abs(np.diff(np.sign(pos[np.abs(pos) > 1e-9]))) > 0
    n_entries = int((np.abs(np.diff((np.abs(pos) > 1e-9).astype(int))) > 0).sum() / 2)
    turn = np.abs(np.diff(pos)).sum() / (len(pos) / HOURS_YR)
    return sh, gross, ann_ret, ann_vol, deploy, n_entries, turn


print(f"{'variant':28s} {'rfadj':>7s} {'grossSR':>8s} {'annret':>7s} {'annvol':>7s} {'deploy':>7s} {'entries':>7s} {'turn/yr':>8s}")
for N in (168, 336, 504):
    for vs in (True, False):
        r = run(N, vs)
        tag = f"N={N} {'volscale' if vs else 'fixed'}"
        if r is None:
            print(tag, "degenerate")
            continue
        sh, gross, ar, av, dep, ne, tu = r
        print(f"{tag:28s} {sh:7.2f} {gross:8.2f} {ar:7.1%} {av:7.1%} {dep:7.1%} {ne:7d} {tu:8.0f}")
