"""
Preliminary: volume-spike exhaustion reversal on SOL-PERP hourly.

Hypothesis: hourly bars with volume z-score > threshold and large |return| are
retail exhaustion — LPs absorbed one-sided flow, mean-revert over next K bars.

Pre-registered:
  market: SOL-PERP
  vol window: 720h (30d) for volume z
  vol_thr: 2.0
  ret_thr (abs bar log-return): 0.015
  hold: 4h
  fee: 5 bp per side
"""
import datetime as dt, math
import numpy as np
import duckdb

DB = "/tmp/alice_flint.duckdb"
VOL_WIN = 720
VOL_THR = 2.0
RET_THR = 0.015
HOLD = 4
FEE_BP = 5.0

def to_ts(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def main():
    con = duckdb.connect(DB, read_only=True)
    start = to_ts("2023-11-01"); end = to_ts("2026-01-21")
    rows = con.execute(
        "SELECT ts, open, close, volume FROM candles WHERE market='SOL-PERP' AND resolution_s=3600 AND ts>=? AND ts<? ORDER BY ts",
        [start, end]).fetchall()
    ts = np.array([r[0] for r in rows], dtype=np.int64)
    op = np.array([r[1] for r in rows], dtype=np.float64)
    cl = np.array([r[2] for r in rows], dtype=np.float64)
    vol = np.array([r[3] for r in rows], dtype=np.float64)
    print(f"bars: {len(ts)}")
    # hourly log return (close-to-close)
    r = np.diff(np.log(cl))
    t_r = ts[1:]
    v = vol[1:]
    n = len(r)
    # rolling volume z
    vz = np.full(n, np.nan)
    for i in range(VOL_WIN, n):
        w = v[i-VOL_WIN:i]
        mu, sd = w.mean(), w.std()
        if sd > 1e-9:
            vz[i] = (v[i] - mu) / sd

    is_end = to_ts("2025-01-21"); oos_end = to_ts("2026-01-21")

    def run(vthr, rthr, hold):
        tr = []
        i = VOL_WIN
        while i < n - hold - 1:
            if not np.isnan(vz[i]) and vz[i] >= vthr and abs(r[i]) >= rthr:
                # fade: direction opposite to bar return
                direction = -1 if r[i] > 0 else 1
                pnl_gross = direction * r[i+1:i+hold+1].sum()
                pnl_net = pnl_gross - 2*(FEE_BP/10000.0)
                tr.append((t_r[i], pnl_gross, pnl_net, direction))
                i += hold + 1
            else:
                i += 1
        return tr

    def stats(name, tr):
        if not tr:
            print(f"{name}: no trades"); return None
        pnl_net = np.array([x[2] for x in tr])
        pnl_g = np.array([x[1] for x in tr])
        tstamps = np.array([x[0] for x in tr])
        years = max(1e-6, (tstamps[-1]-tstamps[0])/(365.25*86400)) if len(tr)>1 else 1
        tpy = len(tr)/years
        def sh(p): return 0.0 if p.std()<1e-12 else p.mean()/p.std()*math.sqrt(tpy)
        eq = np.cumsum(pnl_net); peak = np.maximum.accumulate(eq); dd = (peak-eq).max()
        print(f"{name}: n={len(tr)} yrs={years:.2f} t/y={tpy:.1f} gross Sh={sh(pnl_g):.3f} NET Sh={sh(pnl_net):.3f} mean_net={pnl_net.mean()*1e4:.1f}bp hit={(pnl_net>0).mean()*100:.1f}% DD={dd*100:.1f}%")
        return sh(pnl_net)

    trades = run(VOL_THR, RET_THR, HOLD)
    print(f"\n=== primary (vthr={VOL_THR}, rthr={RET_THR}, hold={HOLD}) ===")
    is_tr = [t for t in trades if t[0] < is_end]
    oos_tr = [t for t in trades if is_end <= t[0] < oos_end]
    all_tr = [t for t in trades if t[0] < oos_end]
    stats("IS", is_tr)
    stats("OOS", oos_tr)
    stats("FULL", all_tr)

    print("\n=== sensitivity vol_thr ===")
    for vt in [1.5, 2.0, 2.5, 3.0]:
        stats(f"vt={vt}", [t for t in run(vt, RET_THR, HOLD) if t[0] < oos_end])
    print("\n=== sensitivity ret_thr ===")
    for rt in [0.005, 0.010, 0.015, 0.020]:
        stats(f"rt={rt}", [t for t in run(VOL_THR, rt, HOLD) if t[0] < oos_end])
    print("\n=== sensitivity hold ===")
    for h in [2, 4, 6, 12]:
        stats(f"h={h}", [t for t in run(VOL_THR, RET_THR, h) if t[0] < oos_end])

if __name__ == "__main__":
    main()
