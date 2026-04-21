"""
Preliminary backtest: SOL-PERP beta-residual mean reversion.
Pre-registered params only. Fees: 5bp taker per side.

IS:  2023-11-01 -> 2025-01-20
OOS: 2025-01-21 -> 2026-01-20
"""
import datetime as dt
import math
import numpy as np
import duckdb

BETA_WIN = 720      # 30d * 24h
Z_WIN = 72          # 72h
Z_THR = 2.0
HOLD = 12           # 12h
FEE_BP = 5.0        # per side

DB = "data/flint.duckdb"

def to_ts(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def load(con, market, start, end):
    rows = con.execute(
        "SELECT ts, close FROM candles WHERE market=? AND resolution_s=3600 AND ts>=? AND ts<? ORDER BY ts",
        [market, start, end]
    ).fetchall()
    ts = np.array([r[0] for r in rows], dtype=np.int64)
    close = np.array([r[1] for r in rows], dtype=np.float64)
    return ts, close

def main():
    con = duckdb.connect(DB, read_only=True)
    start = to_ts("2023-11-01")
    end = to_ts("2026-01-21")

    sol_ts, sol_c = load(con, "SOL-PERP", start, end)
    btc_ts, btc_c = load(con, "BTC-PERP", start, end)
    print(f"SOL bars: {len(sol_ts)}  BTC bars: {len(btc_ts)}")

    common_ts = np.intersect1d(sol_ts, btc_ts)
    s_idx = np.searchsorted(sol_ts, common_ts)
    b_idx = np.searchsorted(btc_ts, common_ts)
    sol = sol_c[s_idx]
    btc = btc_c[b_idx]
    ts = common_ts
    print(f"aligned bars: {len(ts)}  from {dt.datetime.utcfromtimestamp(ts[0])} to {dt.datetime.utcfromtimestamp(ts[-1])}")

    r_sol = np.diff(np.log(sol))
    r_btc = np.diff(np.log(btc))
    t_ret = ts[1:]
    n = len(r_sol)

    beta = np.full(n, np.nan)
    for i in range(BETA_WIN, n):
        xw = r_btc[i-BETA_WIN:i]
        yw = r_sol[i-BETA_WIN:i]
        var = (xw * xw).sum()
        if var > 1e-12:
            beta[i] = (xw * yw).sum() / var

    resid = r_sol - beta * r_btc

    z = np.full(n, np.nan)
    for i in range(BETA_WIN + Z_WIN, n):
        w = resid[i-Z_WIN:i]
        if np.any(np.isnan(w)):
            continue
        cum = w.sum()
        s = resid[i-BETA_WIN:i]
        s = s[~np.isnan(s)]
        if len(s) < 200:
            continue
        sd = s.std() * math.sqrt(Z_WIN)
        if sd > 1e-12:
            z[i] = cum / sd

    is_end_ts = to_ts("2025-01-21")
    oos_end_ts = to_ts("2026-01-21")

    def run(thr, hold):
        tr = []
        i = BETA_WIN + Z_WIN
        while i < n - hold - 1:
            if not np.isnan(z[i]) and abs(z[i]) >= thr:
                direction = -1 if z[i] > 0 else 1
                pnl_gross = direction * r_sol[i+1:i+hold+1].sum()
                pnl_net = pnl_gross - 2*(FEE_BP/10000.0)
                tr.append((t_ret[i], pnl_gross, pnl_net, direction))
                i += hold + 1
            else:
                i += 1
        return tr

    trades = run(Z_THR, HOLD)
    print(f"\ntotal trades: {len(trades)}")

    def stats(name, tr):
        if not tr:
            print(f"{name}: no trades"); return
        pnl_net = np.array([x[2] for x in tr])
        pnl_gross = np.array([x[1] for x in tr])
        tstamps = np.array([x[0] for x in tr])
        if len(tr) > 1:
            years = max(1e-6, (tstamps[-1] - tstamps[0]) / (365.25 * 86400))
        else:
            years = 1
        tpy = len(tr) / years
        def sh(p):
            return 0.0 if p.std() < 1e-12 else p.mean()/p.std()*math.sqrt(tpy)
        print(f"{name}: n={len(tr)}  years={years:.2f}  trades/y={tpy:.1f}")
        print(f"   gross Sharpe: {sh(pnl_gross):.3f}  net Sharpe: {sh(pnl_net):.3f}")
        print(f"   mean_net: {pnl_net.mean()*1e4:.2f} bp/trade  total_net: {pnl_net.sum()*100:.2f}%")
        eq = np.cumsum(pnl_net)
        peak = np.maximum.accumulate(eq)
        dd = peak - eq
        print(f"   max DD (log-equity): {dd.max()*100:.2f}%")
        wins = (pnl_net > 0).sum()
        print(f"   hit rate: {wins/len(tr)*100:.1f}%")

    is_tr = [t for t in trades if t[0] < is_end_ts]
    oos_tr = [t for t in trades if is_end_ts <= t[0] < oos_end_ts]
    all_tr = [t for t in trades if t[0] < oos_end_ts]

    print("\n=== IS (2023-11 -> 2025-01-20) ===")
    stats("IS", is_tr)
    print("\n=== OOS (2025-01-21 -> 2026-01-20) ===")
    stats("OOS", oos_tr)
    print("\n=== FULL ===")
    stats("FULL", all_tr)

    print("\n=== sensitivity: thr in {1.5,2.0,2.5} hold=12 ===")
    for thr in [1.5, 2.0, 2.5]:
        tr = [t for t in run(thr, 12) if t[0] < oos_end_ts]
        if tr:
            a = np.array([t[2] for t in tr])
            ts_ = np.array([t[0] for t in tr])
            yrs = (ts_[-1]-ts_[0])/(365.25*86400) if len(tr)>1 else 1
            tpy = len(a)/max(yrs, 1e-6)
            print(f"  thr={thr}: n={len(a)}  net Sharpe={a.mean()/a.std()*math.sqrt(tpy):.3f}")

    print("\n=== sensitivity: hold in {6,12,24} thr=2.0 ===")
    for hold in [6, 12, 24]:
        tr = [t for t in run(2.0, hold) if t[0] < oos_end_ts]
        if tr:
            a = np.array([t[2] for t in tr])
            ts_ = np.array([t[0] for t in tr])
            yrs = (ts_[-1]-ts_[0])/(365.25*86400) if len(tr)>1 else 1
            tpy = len(a)/max(yrs, 1e-6)
            print(f"  hold={hold}h: n={len(a)}  net Sharpe={a.mean()/a.std()*math.sqrt(tpy):.3f}")

if __name__ == "__main__":
    main()
