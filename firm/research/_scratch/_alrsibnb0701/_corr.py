import numpy as np, duckdb
from datetime import datetime, timezone
from pathlib import Path
from flint.models import Candle
from flint.strategy.loader import load_user_strategy
from flint.backtest.engine import BacktestEngine
con=duckdb.connect('data/flint.duckdb',read_only=True)
S=int(datetime(2023,11,1,tzinfo=timezone.utc).timestamp());E=int(datetime(2026,4,1,tzinfo=timezone.utc).timestamp())
def candles(mk):
    rows=con.execute("SELECT ts,open,high,low,close,volume FROM candles WHERE market=? AND resolution_s=3600 AND ts>=? AND ts<? ORDER BY ts",[mk+'-PERP',S,E]).fetchall()
    return [Candle(ts=r[0],open=r[1],high=r[2],low=r[3],close=r[4],volume=r[5],market=mk+'-PERP',resolution_s=3600) for r in rows]
tmpl=Path("firm/signals/sig_injrndrv0701/strategy.py").read_text()
def build(primary,hedge):
    c=tmpl.replace('PRIMARY = "INJ-PERP"','PRIMARY = "%s-PERP"'%primary).replace('HEDGE = "RENDER-PERP"','HEDGE = "%s-PERP"'%hedge)
    return load_user_strategy(c)
def eqcurve(primary,hedge):
    strat=build(primary,hedge)
    eng=BacktestEngine(strat,initial_capital=10000.0,fee_rate=0.0005)
    cm={primary+'-PERP':candles(primary),hedge+'-PERP':candles(hedge)}
    res=eng.run(cm)
    # map equity curve to primary bar timestamps
    prim=max(cm,key=lambda k:len(cm[k]))
    ts=[c.ts for c in cm[prim]]
    ec=res.equity_curve
    n=min(len(ts),len(ec))
    return dict(zip(ts[:n],ec[:n]))
pairs={"INJ/SEI":("INJ","SEI"),"INJ/TIA":("INJ","TIA"),"INJ/RENDER":("INJ","RENDER"),"AVAX/RENDER":("AVAX","RENDER")}
curves={k:eqcurve(*v) for k,v in pairs.items()}
def rets(d):
    ks=sorted(d); v=np.array([d[k] for k in ks]); r=np.diff(v)/v[:-1]; return dict(zip(ks[1:],r))
R={k:rets(v) for k,v in curves.items()}
base=R["INJ/SEI"]
for k in ["INJ/TIA","INJ/RENDER","AVAX/RENDER"]:
    common=sorted(set(base)&set(R[k]))
    a=np.array([base[t] for t in common]);b=np.array([R[k][t] for t in common])
    # drop bars where both flat (zero return) to focus on active-PnL corr
    m=(a!=0)|(b!=0)
    c=np.corrcoef(a[m],b[m])[0,1] if m.sum()>10 else float('nan')
    print("INJ/SEI vs %-12s corr=%.3f  (n=%d active bars)"%(k,c,m.sum()))
