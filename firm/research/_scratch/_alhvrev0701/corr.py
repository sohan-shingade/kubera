# Correlate signed-PnL (equity-curve returns) between the TIA vol-gate thrust fade
# and the existing TIA cells (tiafundrv, tiacarry) — the reviewer's independence test.
from pathlib import Path
import numpy as np, duckdb, shutil, tempfile, os
from orchestrator import flint_bridge as fb
from flint.strategy.loader import load_user_strategy
from flint.backtest.engine import BacktestEngine

START,END="2023-11-01","2026-04-01"
MKT="TIA-PERP"
start_ts=int(fb.datetime.fromisoformat(START).replace(tzinfo=fb.timezone.utc).timestamp())
end_ts=int(fb.datetime.fromisoformat(END).replace(tzinfo=fb.timezone.utc).timestamp())

# snapshot db
fd,snap=tempfile.mkstemp(suffix=".duckdb"); os.close(fd)
shutil.copy2("data/flint.duckdb",snap)
if os.path.exists("data/flint.duckdb.wal"): shutil.copy2("data/flint.duckdb.wal",snap+".wal")
conn=duckdb.connect(snap)
candles=fb._read_candles(conn,MKT,3600,start_ts,end_ts)
funding=fb._read_funding_rates(conn,"hyperliquid",MKT,start_ts,end_ts)
conn.close()

def eqret(path,use_funding):
    strat=load_user_strategy(Path(path).read_text())
    eng=BacktestEngine(strat,initial_capital=10000.0,fee_rate=0.0005,
                       funding_rates=(funding if use_funding else []))
    res=eng.run(candles)
    eq=np.array([p[1] if isinstance(p,(tuple,list)) else p for p in res.equity_curve],dtype=float)
    return np.diff(eq)/eq[:-1]

mine=eqret("firm/research/_scratch/_alhvrev0701/strat_probe.py",False)
fund=eqret("firm/signals/sig_tiafundrv629/strategy.py",True)
carry=eqret("firm/signals/sig_tiacarry0627/strategy.py",True)

def corr(a,b):
    n=min(len(a),len(b)); a,b=a[-n:],b[-n:]
    # only bars where at least one is active
    m=(a!=0)|(b!=0)
    if m.sum()<30: return None,m.sum()
    return round(float(np.corrcoef(a[m],b[m])[0,1]),3), int(m.sum())
print("len mine/fund/carry:",len(mine),len(fund),len(carry))
print("corr vs tiafundrv :",corr(mine,fund))
print("corr vs tiacarry  :",corr(mine,carry))
