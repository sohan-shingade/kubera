"""
Exact replica of bridge momentum template behavior.
Rule: if close/close_{t-N} > 1 + thr_pct/100 -> BUY, < 1 - thr_pct/100 -> SELL, else HOLD.
Position flips on state change; hold continuous; fee per flip (5bp per side * 2 = 10 bp round trip).
"""
import datetime as dt, math
import numpy as np
import duckdb

DB = "/tmp/alice_flint.duckdb"
FEE_BP = 5.0  # per side

def to_ts(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def simulate(ts, cl, lookback, thr_pct, fee_bp=5.0):
    """Return per-bar equity net of fees, and list of trades (entry, exit, pnl_net, dir)."""
    n = len(cl)
    pos = 0  # -1, 0, +1
    entry_i = -1
    trades = []
    bar_ret = np.diff(np.log(cl))
    # per-bar pnl accumulating
    pnl_bars = np.zeros(n-1)
    for i in range(lookback, n-1):
        past = cl[i-lookback]
        if past <= 0:
            sig = 0
        else:
            roc = (cl[i] - past) / past * 100.0
            if roc > thr_pct: sig = 1
            elif roc < -thr_pct: sig = -1
            else: sig = pos  # HOLD keeps previous? Bridge returns HOLD which means no-change
        # position change?
        if sig != pos and sig != 0:
            # close prior (if any)
            if pos != 0:
                pnl = pos * (math.log(cl[i]) - math.log(cl[entry_i])) - (fee_bp/10000.0)
                trades.append((ts[entry_i], ts[i], pnl, pos))
            pos = sig
            entry_i = i
            # entry fee
            pnl_bars[i] -= (fee_bp/10000.0)
        elif sig == 0 and pos != 0:
            pass  # keep pos
        # accumulate next-bar return
        pnl_bars[i] = pnl_bars[i] + pos * bar_ret[i] if i < n-1 else pnl_bars[i]
    return pnl_bars, trades

def stats(name, pnl_bars, trades, t_start, t_end, bar_ts):
    mask = (bar_ts[:-1] >= t_start) & (bar_ts[:-1] < t_end)
    p = pnl_bars[mask]
    if p.size < 10:
        print(f"  {name}: too few bars"); return
    mu = p.mean(); sd = p.std()
    sh = 0.0 if sd < 1e-12 else mu/sd*math.sqrt(24*365)
    eq = np.cumsum(p); dd = (np.maximum.accumulate(eq)-eq).max()
    tr_in = [t for t in trades if t_start<=t[0]<t_end]
    print(f"  {name}: bars={p.size} sharpe_annual_net={sh:.3f} total={p.sum()*100:.2f}% DD={dd*100:.1f}% trades={len(tr_in)}")

def main():
    con = duckdb.connect(DB, read_only=True)
    start = to_ts("2023-11-01"); end = to_ts("2026-01-22")
    is_start = start; is_end = to_ts("2025-01-21")
    oos_start = is_end; oos_end = to_ts("2026-01-21")
    for market in ["BTC-PERP", "ETH-PERP", "SOL-PERP"]:
        rows = con.execute(
            "SELECT ts, close FROM candles WHERE market=? AND resolution_s=3600 AND ts>=? AND ts<? ORDER BY ts",
            [market, start, end]).fetchall()
        ts = np.array([r[0] for r in rows], dtype=np.int64)
        cl = np.array([r[1] for r in rows], dtype=np.float64)
        print(f"\n=== {market} bridge-momentum exact (thr=5%) ===")
        for lb in [24, 72, 168, 336, 720]:
            pnl, trades = simulate(ts, cl, lookback=lb, thr_pct=5.0)
            print(f"\n  -- lookback={lb}h --")
            stats("IS ", pnl, trades, is_start, is_end, ts)
            stats("OOS", pnl, trades, oos_start, oos_end, ts)
            stats("FULL", pnl, trades, is_start, oos_end, ts)

if __name__ == "__main__":
    main()
