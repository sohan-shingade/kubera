import duckdb, pandas as pd, numpy as np
from datetime import datetime, timezone

c = duckdb.connect('/tmp/flint_ro.duckdb', read_only=True)
df = c.execute("""SELECT ts, close FROM candles 
                  WHERE market='BTC-PERP' AND resolution_s=86400 
                  ORDER BY ts""").fetchdf()
df['dt'] = pd.to_datetime(df.ts, unit='s', utc=True)
df = df.set_index('dt')
df['logret'] = np.log(df.close).diff()
# Pre-specified params (not tuned): momentum=7d, vol lookback=7d, regime window=90d, entry=positive momentum + vol in bottom 40% of 90d, hold=2d
MOM = 7
VOL = 7
REG = 90
HOLD = 2
df['mom'] = df.logret.rolling(MOM).sum().shift(1)  # signal known at bar open
df['rv'] = df.logret.rolling(VOL).std().shift(1)
df['rv_pct'] = df.rv.rolling(REG).rank(pct=True)

# Position: +1 when mom>0 AND rv_pct<0.40, held for HOLD days
cond = (df.mom > 0) & (df.rv_pct < 0.40)
df['pos_raw'] = cond.astype(int)
# Average over HOLD-day holding: position at day t is avg of entries over last HOLD days
df['pos'] = df['pos_raw'].rolling(HOLD).mean()
df['strat_ret'] = df['pos'].shift(1) * df['logret']  # execute next bar

# Split IS/OOS and OOS-gap (≥90d from 2026-04-19)
df_full = df.dropna().copy()
is_end = '2025-01-01'
oos_end = '2026-01-19'  # 90d before today
is_df = df_full.loc[:is_end]
oos_df = df_full.loc[is_end:oos_end]
full_df = df_full.loc[:oos_end]

def stats(x, label):
    r = x['strat_ret'].dropna()
    if len(r)==0: 
        print(label, "empty"); return
    mu, sd = r.mean(), r.std()
    sharpe = (mu/sd)*np.sqrt(365) if sd>0 else 0
    active_days = int(x['pos'].fillna(0).gt(0).sum())
    turnover = int(x['pos_raw'].diff().abs().fillna(0).sum())
    cum = r.cumsum()
    mdd = (cum.cummax() - cum).max()
    print(f"{label}: n={len(r)} active_days={active_days} turnover_entries={turnover} sharpe={sharpe:.2f} mdd_logret={mdd:.3f}")

stats(is_df, "IS 2023-11→2025-01")
stats(oos_df, "OOS 2025-01→2026-01-19 (90d gap)")
stats(full_df, "FULL")

# yearly
df_full['year'] = df_full.index.year
for y, g in df_full.groupby('year'):
    r = g['strat_ret'].dropna()
    if len(r)>10:
        print(f"year {y}: n={len(r)} sharpe={(r.mean()/r.std())*np.sqrt(365) if r.std()>0 else 0:.2f}")

# sensitivity: 1 variant each side on key params
print("---sensitivity (single knob each, not tuned ex-post)---")
for MOM2 in [5, 10, 14]:
    d2 = df.copy()
    d2['mom'] = d2.logret.rolling(MOM2).sum().shift(1)
    d2['rv'] = d2.logret.rolling(VOL).std().shift(1)
    d2['rv_pct'] = d2.rv.rolling(REG).rank(pct=True)
    d2['pos_raw'] = ((d2.mom>0)&(d2.rv_pct<0.40)).astype(int)
    d2['pos'] = d2.pos_raw.rolling(HOLD).mean()
    d2['strat_ret'] = d2.pos.shift(1) * d2.logret
    r = d2.loc[:oos_end,'strat_ret'].dropna()
    sh=(r.mean()/r.std())*np.sqrt(365) if r.std()>0 else 0
    print(f"MOM={MOM2} full_sharpe={sh:.2f} n={len(r)}")
for VOL2 in [5, 14]:
    d2=df.copy()
    d2['rv']=d2.logret.rolling(VOL2).std().shift(1)
    d2['rv_pct']=d2.rv.rolling(REG).rank(pct=True)
    d2['pos_raw']=((d2.mom>0)&(d2.rv_pct<0.40)).astype(int)
    d2['pos']=d2.pos_raw.rolling(HOLD).mean()
    d2['strat_ret']=d2.pos.shift(1)*d2.logret
    r=d2.loc[:oos_end,'strat_ret'].dropna()
    sh=(r.mean()/r.std())*np.sqrt(365) if r.std()>0 else 0
    print(f"VOL={VOL2} full_sharpe={sh:.2f}")
for THR in [0.3, 0.5]:
    d2=df.copy()
    d2['mom']=d2.logret.rolling(MOM).sum().shift(1)
    d2['rv']=d2.logret.rolling(VOL).std().shift(1)
    d2['rv_pct']=d2.rv.rolling(REG).rank(pct=True)
    d2['pos_raw']=((d2.mom>0)&(d2.rv_pct<THR)).astype(int)
    d2['pos']=d2.pos_raw.rolling(HOLD).mean()
    d2['strat_ret']=d2.pos.shift(1)*d2.logret
    r=d2.loc[:oos_end,'strat_ret'].dropna()
    sh=(r.mean()/r.std())*np.sqrt(365) if r.std()>0 else 0
    print(f"THR={THR} full_sharpe={sh:.2f}")

# tx cost approx: 48h hold, ~2 round-trips per week entries when active; Hyperliquid BTC-PERP taker ~2.5bp+2.5bp = 5bp round trip
# Approximate: gross Sharpe penalty
r = df_full.loc[:oos_end,'strat_ret'].dropna()
entries = int(df_full.loc[:oos_end,'pos_raw'].diff().abs().fillna(0).sum()/2)  # round-trips
tc_bps = 5.0
yrs = (df_full.loc[:oos_end].index[-1] - df_full.loc[:oos_end].index[0]).days/365.25
tc_annual_drag_ret = entries * (tc_bps/1e4) / yrs
print(f"round_trips={entries} yrs={yrs:.2f} tc_drag_annual_ret={tc_annual_drag_ret:.4f}")
mu_ann = r.mean()*365
sd_ann = r.std()*np.sqrt(365)
print(f"gross_ann_ret={mu_ann:.4f} sd_ann={sd_ann:.4f} net_sharpe={((mu_ann-tc_annual_drag_ret)/sd_ann):.2f}")
