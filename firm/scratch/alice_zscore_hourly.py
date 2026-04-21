"""
Close-price z-score mean reversion (single-market, bridge zscore template).
Hourly, lookback 120h z-score, entry |z|>=2, exit |z|<=0.5 or 24h hold.
Long-short, direction=-sign(z). Fee: 5 bp per side.
"""
import datetime as dt, math
import numpy as np
import duckdb

DB = "/tmp/alice_flint.duckdb"
Z_WIN = 120
Z_IN = 2.0
Z_OUT = 0.5
MAX_HOLD = 24
FEE_BP = 5.0

def to_ts(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def run_market(con, market, start, end):
    rows = con.execute(
        "SELECT ts, close FROM candles WHERE market=? AND resolution_s=3600 AND ts>=? AND ts<? ORDER BY ts",
        [market, start, end]).fetchall()
    ts = np.array([r[0] for r in rows], dtype=np.int64)
    cl = np.array([r[1] for r in rows], dtype=np.float64)
    n = len(cl)
    # log price
    lp = np.log(cl)
    z = np.full(n, np.nan)
    for i in range(Z_WIN, n):
        w = lp[i-Z_WIN:i]
        mu, sd = w.mean(), w.std()
        if sd > 1e-9:
            z[i] = (lp[i] - mu) / sd

    trades = []
    in_pos = False; entry_i = -1; direction = 0
    for i in range(Z_WIN, n-1):
        if not in_pos:
            if not np.isnan(z[i]) and abs(z[i]) >= Z_IN:
                direction = -1 if z[i] > 0 else 1
                entry_i = i
                in_pos = True
        else:
            held = i - entry_i
            exit_ = False
            if not np.isnan(z[i]) and abs(z[i]) <= Z_OUT:
                exit_ = True
            elif held >= MAX_HOLD:
                exit_ = True
            if exit_:
                pnl = direction * (lp[i] - lp[entry_i]) - 2*(FEE_BP/10000.0)
                trades.append((ts[entry_i], ts[i], pnl, direction, held))
                in_pos = False
    return trades, ts

def stats(name, tr):
    if not tr: print(f"  {name}: none"); return
    p = np.array([t[2] for t in tr])
    tstamps = np.array([t[0] for t in tr])
    yrs = max(1e-6, (tstamps[-1]-tstamps[0])/(365.25*86400)) if len(tr)>1 else 1
    tpy = len(tr)/yrs
    sh = 0.0 if p.std()<1e-12 else p.mean()/p.std()*math.sqrt(tpy)
    eq = np.cumsum(p); dd = (np.maximum.accumulate(eq)-eq).max()
    avg_h = np.mean([t[4] for t in tr])
    print(f"  {name}: n={len(tr)} yrs={yrs:.2f} t/y={tpy:.1f} NET_Sh={sh:.3f} mean={p.mean()*1e4:.1f}bp hit={(p>0).mean()*100:.1f}% DD={dd*100:.1f}% avg_hold={avg_h:.1f}h")

def main():
    con = duckdb.connect(DB, read_only=True)
    start = to_ts("2023-11-01"); end = to_ts("2026-01-22")
    is_end = to_ts("2025-01-21"); oos_end = to_ts("2026-01-21")
    for market in ["BTC-PERP", "ETH-PERP", "SOL-PERP"]:
        trades, _ = run_market(con, market, start, end)
        print(f"\n=== {market} zscore-{Z_WIN}h in={Z_IN} out={Z_OUT} maxhold={MAX_HOLD}h ===")
        stats("IS", [t for t in trades if t[0] < is_end])
        stats("OOS", [t for t in trades if is_end<=t[0]<oos_end])
        stats("FULL", [t for t in trades if t[0]<oos_end])

if __name__ == "__main__":
    main()
