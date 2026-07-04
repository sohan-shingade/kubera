import pathlib, re
from orchestrator.flint_bridge import run_backtest
base = pathlib.Path("firm/research/_scratch/_btcfailbreak/strategy.py").read_text()
# flip to CONTINUATION: invert the two sig assignments
cont = base.replace("sig = -1", "sig = +1   # CONT").replace("sig = 1\n        if self.long_only", "sig = -1\n        if self.long_only")
# fix long_only filter meaning: in cont, long when failed-high-poke continues up
outdir = pathlib.Path("firm/research/_scratch/_btcfailbreak")
def mk(n,hold,lo):
    s=cont
    s=re.sub(r"n: int = \d+",f"n: int = {n}",s)
    s=re.sub(r"hold: int = \d+",f"hold: int = {hold}",s)
    s=re.sub(r"long_only: bool = \w+",f"long_only: bool = {lo}",s)
    p=outdir/f"_c_{n}_{hold}_{lo}.py"; p.write_text(s); return p
cfg=dict(start_date="2023-11-01",end_date="2024-11-01",initial_capital=10000.0,
  universe="BTC-PERP on Hyperliquid",store_path="data/flint.duckdb",
  raw_output_dir=str(outdir/"raw"),include_funding=False,resolution_s=3600)
print("CONTINUATION (sign-flipped):")
print(f"{'n':4}{'h':4}{'lo':6}{'oos':>8}{'gross':>8}{'tr':>6}{'turn':>8}{'dd':>8}")
for n,h,lo in [(72,24,"False"),(72,48,"False"),(168,24,"False"),(168,48,"False"),(72,24,"True"),(168,24,"True")]:
    p=mk(n,h,lo)
    try:
        r=run_backtest(p,dict(cfg))
        print(f"{n:4}{h:4}{lo:6}{r['oos_sharpe']:8.3f}{r['oos_sharpe_gross']:8.3f}{r['trades_count']:6d}{r['turnover_annualized']:8.1f}{r['max_drawdown_pct']:8.1f}")
    except Exception as e:
        print(n,h,lo,"ERR",str(e)[:70])
