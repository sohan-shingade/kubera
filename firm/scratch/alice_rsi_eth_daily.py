"""
RSI-14 daily oversold mean reversion on ETH-PERP.
Pre-registered: rsi_period=14, oversold=30, overbought=70 (exit), fee=5bp/side.
IS: 2023-11-01 -> 2025-01-20 ; OOS: 2025-01-21 -> 2026-01-20.
"""
import datetime as dt, math
import numpy as np
import duckdb

DB = "/tmp/alice_flint.duckdb"
RSI_N = 14
OS = 30.0
OB = 50.0   # exit when RSI crosses 50 back
MAX_HOLD = 14   # days
FEE_BP = 5.0

def to_ts(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def rsi(close, n=14):
    r = np.diff(close)
    up = np.where(r>0, r, 0.0); dn = np.where(r<0, -r, 0.0)
    au = np.full(len(close), np.nan); ad = np.full(len(close), np.nan)
    au[n] = up[:n].mean(); ad[n] = dn[:n].mean()
    for i in range(n+1, len(close)):
        au[i] = (au[i-1]*(n-1) + up[i-1]) / n
        ad[i] = (ad[i-1]*(n-1) + dn[i-1]) / n
    rs = np.where(ad>0, au/ad, np.inf)
    return 100 - 100/(1+rs)

def main():
    con = duckdb.connect(DB, read_only=True)
    start = to_ts("2023-11-01"); end = to_ts("2026-01-22")
    for market in ["ETH-PERP", "BTC-PERP", "SOL-PERP"]:
        rows = con.execute(
            "SELECT ts, close FROM candles WHERE market=? AND resolution_s=86400 AND ts>=? AND ts<? ORDER BY ts",
            [market, start, end]).fetchall()
        ts = np.array([r[0] for r in rows], dtype=np.int64)
        cl = np.array([r[1] for r in rows], dtype=np.float64)
        if len(cl) < 50:
            print(f"{market}: only {len(cl)} bars"); continue
        rsi_v = rsi(cl, RSI_N)
        # simulate long-only oversold bounces
        trades = []
        in_pos = False; entry_i = -1
        for i in range(RSI_N+1, len(cl)-1):
            if not in_pos and not np.isnan(rsi_v[i]) and rsi_v[i] < OS:
                in_pos = True; entry_i = i
            elif in_pos:
                held = i - entry_i
                if rsi_v[i] > OB or held >= MAX_HOLD:
                    pnl = math.log(cl[i]/cl[entry_i]) - 2*(FEE_BP/10000.0)
                    trades.append((ts[entry_i], ts[i], pnl, held))
                    in_pos = False

        is_end = to_ts("2025-01-21"); oos_end = to_ts("2026-01-21")
        def stats(name, tr):
            if not tr: print(f"  {name}: none"); return
            p = np.array([t[2] for t in tr])
            tstamps = np.array([t[0] for t in tr])
            yrs = max(1e-6, (tstamps[-1]-tstamps[0])/(365.25*86400)) if len(tr)>1 else 1
            tpy = len(tr)/yrs
            sh = 0.0 if p.std()<1e-12 else p.mean()/p.std()*math.sqrt(tpy)
            eq = np.cumsum(p); dd = (np.maximum.accumulate(eq)-eq).max()
            print(f"  {name}: n={len(tr)} yrs={yrs:.2f} t/y={tpy:.1f} NET_Sh={sh:.3f} mean={p.mean()*100:.2f}% hit={(p>0).mean()*100:.1f}% DD={dd*100:.1f}% avg_hold={np.mean([t[3] for t in tr]):.1f}d")
        print(f"\n=== {market} RSI14 OS<{OS} exit>{OB} or {MAX_HOLD}d ===")
        stats("IS", [t for t in trades if t[0] < is_end])
        stats("OOS", [t for t in trades if is_end<=t[0]<oos_end])
        stats("FULL", [t for t in trades if t[0]<oos_end])

if __name__ == "__main__":
    main()
