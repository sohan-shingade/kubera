"""IS screen for BTC regime-gated reversal. Pyth-only hourly, clean window.
Pre-registered 4 variants only. IS = 2023-11-01 -> 2024-12-31."""
import duckdb, numpy as np
from datetime import datetime, timezone

def ts(s): return int(datetime.strptime(s,"%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())

con = duckdb.connect("data/flint.duckdb", read_only=True)
IS0, IS1 = ts("2023-11-01"), ts("2024-12-31")
rows = con.execute(
    "SELECT ts, close FROM candles WHERE market='BTC-PERP' AND resolution_s=3600 "
    "AND venue='pyth' AND ts>=? AND ts<=? ORDER BY ts", [IS0, IS1]).fetchall()
t = np.array([r[0] for r in rows], float)
c = np.array([r[1] for r in rows], float)
print(f"IS bars: {len(c)}  {datetime.utcfromtimestamp(t[0])} -> {datetime.utcfromtimestamp(t[-1])}")
r = np.diff(np.log(c))                      # hourly log returns, len N-1 aligned to c[1:]

ZW, ERW = 24, 168
FEE = 0.0005                                # 5bp per side taker

def zscore(i):
    w = c[i-ZW:i]
    m, s = w.mean(), w.std()
    return (c[i]-m)/s if s>0 else 0.0

def eff_ratio(i):
    w = c[i-ERW:i+1]
    net = abs(w[-1]-w[0])
    path = np.abs(np.diff(w)).sum()
    return net/path if path>0 else 0.0

def backtest(z_thr, hold, er_thr):
    # always start flat; on |z|>z_thr AND ER<er_thr -> fade (pos=-sign(z)) for `hold` hrs
    pos = np.zeros(len(c))
    i = ERW
    trades = 0
    while i < len(c)-hold:
        z = zscore(i); er = eff_ratio(i)
        if abs(z) > z_thr and er < er_thr:
            side = -np.sign(z)
            pos[i:i+hold] = side
            trades += 1
            i += hold
        else:
            i += 1
    # pnl: position held over [i,i+1) earns r[i] (= log ret c[i]->c[i+1])
    posr = pos[:-1]                          # align to r (len N-1)
    gross = posr * r
    # fees on position changes
    dpos = np.abs(np.diff(np.concatenate([[0.0], pos])))
    fees = dpos * FEE
    net = gross - fees[:-1]
    if net.std() == 0: return 0,0,0,trades
    ann = np.sqrt(365.25*24)
    sh_gross = gross.mean()/gross.std()*ann if gross.std()>0 else 0
    sh_net   = net.mean()/net.std()*ann
    deploy = (pos!=0).mean()
    return sh_gross, sh_net, deploy, trades

print(f"{'variant':28} {'gross':>7} {'net':>7} {'deploy':>7} {'trades':>7}")
for z_thr, hold, er_thr in [(2.0,24,0.30),(2.5,24,0.30),(2.0,24,0.40),(2.5,24,0.40)]:
    g,n,d,tr = backtest(z_thr,hold,er_thr)
    print(f"z{z_thr} h{hold} er{er_thr:<14} {g:7.3f} {n:7.3f} {d:7.2%} {tr:7d}")

# baseline: ungated fade (proves the gate adds value)
print("--- ungated baselines (er_thr=1.0) ---")
for z_thr in [2.0,2.5]:
    g,n,d,tr = backtest(z_thr,24,1.0)
    print(f"z{z_thr} h24 UNGATED          {g:7.3f} {n:7.3f} {d:7.2%} {tr:7d}")

# diagnostics: is the ER gate actually doing anything?
ers = np.array([eff_ratio(i) for i in range(ERW, len(c))])
print("\n--- ER(168h) distribution on IS ---")
for q in [10,25,50,75,90,95,99]:
    print(f"  p{q}: {np.percentile(ers,q):.3f}")
print(f"  frac ER<0.30: {(ers<0.30).mean():.1%}   frac ER<0.40: {(ers<0.40).mean():.1%}")

# OOS characterization (2025-01-01 -> 2025-10-26, pre-dup clean)
OOS0, OOS1 = ts("2025-01-01"), ts("2025-10-26")
rows2 = con.execute(
    "SELECT ts, close FROM candles WHERE market='BTC-PERP' AND resolution_s=3600 "
    "AND venue='pyth' AND ts>=? AND ts<=? ORDER BY ts", [OOS0, OOS1]).fetchall()
c = np.array([r[1] for r in rows2], float); r = np.diff(np.log(c))
print(f"\n=== OOS bars: {len(c)} ===")
for z_thr in [2.0,2.5]:
    for er in [0.30,1.0]:
        g,n,d,tr = backtest(z_thr,24,er)
        tag = f"z{z_thr} h24 er{er}"
        print(f"{tag:22} gross{g:7.3f} net{n:7.3f} deploy{d:7.1%} trades{tr:5d}")
