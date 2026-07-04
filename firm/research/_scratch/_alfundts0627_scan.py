import numpy as np
from flint.store import FlintStore
s=FlintStore('data/flint.duckdb')
mkts=['ARB','AVAX','BNB','BTC','DOGE','ETH','LINK','SOL','SUI','TIA','WIF','XRP']
HOUR=3600
def load(m):
    c=s.query_candles(f'{m}-PERP',HOUR)
    f=s.query_funding_rates(f'{m}-PERP',venue='hyperliquid')
    fmap={fr.ts:fr.rate for fr in f}
    ts=np.array([x.ts for x in c]); px=np.array([x.close for x in c],float)
    fr=np.array([fmap.get(t,np.nan) for t in ts],float)
    return ts,px,fr
def ann_sharpe(r):
    r=r[np.isfinite(r)]
    if r.std()==0 or len(r)<100: return 0.0
    return r.mean()/r.std()*np.sqrt(24*365)
def evalpos(px,pos,fr,fee=5e-4):
    ret=np.diff(np.log(px))
    pos=pos[:-1]                      # position held into next bar
    fr=fr[1:]                          # funding paid at next bar
    pnl=pos*ret - pos*np.nan_to_num(fr) # funding: long pays positive funding
    turn=np.abs(np.diff(np.concatenate([[0],pos])))
    pnl=pnl - turn*fee
    return pnl
def voltarget(raw,px,tv=0.01,lb=72):
    ret=np.diff(np.log(px)); ret=np.concatenate([[0],ret])
    vol=np.array([np.nan if i<lb else ret[i-lb:i].std() for i in range(len(px))])
    scale=np.clip(tv/np.where(vol>0,vol,np.nan),0,3)
    return raw*scale
def ewm(x,span):
    a=2/(span+1); out=np.full_like(x,np.nan); acc=None
    for i,v in enumerate(x):
        if not np.isfinite(v): out[i]=acc if acc is not None else np.nan; continue
        acc=v if acc is None else a*v+(1-a)*acc
        out[i]=acc
    return out
def splitstats(px,pos,fr,name):
    pnl=evalpos(px,pos,fr)
    n=len(pnl); h=int(n*0.7)
    full=ann_sharpe(pnl); IS=ann_sharpe(pnl[:h]); OOS=ann_sharpe(pnl[h:])
    dep=np.mean(np.abs(pos[:-1])>1e-6)
    turn_yr=np.sum(np.abs(np.diff(np.concatenate([[0],pos[:-1]]))))/ (n/(24*365))
    print(f"{name:36s} full {full:+.2f}  IS {IS:+.2f}  OOS {OOS:+.2f}  dep {dep:.0%} turn {turn_yr:5.0f}x")
    return OOS
for m in mkts:
    ts,px,fr=load(m)
    if len(px)<5000: continue
    # signal A: funding term-structure slope fade
    fs=ewm(fr,8); fl=ewm(fr,168); slope=fs-fl
    sd=np.array([np.nan if i<336 else np.nanstd(slope[i-336:i]) for i in range(len(slope))])
    zA=slope/np.where(sd>0,sd,np.nan)
    posA=voltarget(-np.tanh(zA),px)
    splitstats(px,np.nan_to_num(posA),fr,f"{m} fundTS-fade")

print("\n=== broad scan: vol-targeted signals, date-split, net of fees+funding ===")
def trail_ret(px,lb):
    out=np.full_like(px,np.nan)
    out[lb:]=np.log(px[lb:]/px[:-lb])
    return out
for m in mkts:
    ts,px,fr=load(m)
    if len(px)<5000: continue
    for lb in (168,336,720):
        raw=np.sign(trail_ret(px,lb))
        pos=np.nan_to_num(voltarget(raw,px))
        splitstats(px,pos,fr,f"{m} TSMOM{lb}h")
    # Donchian breakout continuation, hold-based via channel
    for N in (336,720):
        hi=np.array([np.nan if i<N else px[i-N:i].max() for i in range(len(px))])
        lo=np.array([np.nan if i<N else px[i-N:i].min() for i in range(len(px))])
        raw=np.where(px>hi,1.0,np.where(px<lo,-1.0,np.nan))
        # ffill
        st=np.nan; out=np.full_like(px,np.nan)
        for i in range(len(px)):
            if np.isfinite(raw[i]): st=raw[i]
            out[i]=st
        pos=np.nan_to_num(voltarget(out,px))
        splitstats(px,pos,fr,f"{m} Donch{N}")

print("\n=== short-horizon reversion (contrarian), vol-targeted, net ===")
for m in mkts:
    ts,px,fr=load(m)
    if len(px)<5000: continue
    for lb in (24,48,72):
        raw=-np.sign(trail_ret(px,lb))
        pos=np.nan_to_num(voltarget(raw,px))
        splitstats(px,pos,fr,f"{m} REV{lb}h")

print("\n=== regime: efficiency-ratio-gated 336h trend vs ungated ===")
def er(px,n):  # Kaufman efficiency ratio
    out=np.full_like(px,np.nan)
    for i in range(n,len(px)):
        change=abs(px[i]-px[i-n]); vol=np.sum(np.abs(np.diff(px[i-n:i+1])))
        out[i]=change/vol if vol>0 else 0
    return out
for m in ['ARB','AVAX','DOGE','SUI','TIA','WIF','BNB']:
    ts,px,fr=load(m)
    if len(px)<5000: continue
    raw=np.sign(trail_ret(px,336))
    e=er(px,336)
    for thr in (0.25,0.35):
        gated=np.where(e>thr,raw,0.0)
        pos=np.nan_to_num(voltarget(gated,px))
        splitstats(px,pos,fr,f"{m} ERgate336 thr{thr}")

print("\n=== vol-managed inverse-variance LONG (daily vol) ===")
def daily_vol(px,lb_d=20):
    # hourly px -> use 24h returns std over lb_d days
    r=np.concatenate([[0],np.diff(np.log(px))])
    out=np.full_like(px,np.nan); w=lb_d*24
    for i in range(w,len(px)): out[i]=r[i-w:i].std()*np.sqrt(24)
    return out
for m in ['ARB','AVAX','DOGE','SUI','ETH','BTC']:
    ts,px,fr=load(m)
    if len(px)<5000: continue
    dv=daily_vol(px)
    target=0.04
    pos=np.nan_to_num(np.clip(target/np.where(dv>0,dv,np.nan),0,2.0))  # long-only scaled
    splitstats(px,pos,fr,f"{m} VolManagedLong")

print("\n=== CARRY-HARVEST gated by trend agreement (collect funding, only when trend agrees) ===")
# pos = side that COLLECTS funding (-sign(funding)) but only if it agrees with 336h trend; else flat
for m in mkts:
    ts,px,fr=load(m)
    if len(px)<5000: continue
    frs=ewm(fr,24)                      # smoothed funding (avoid hourly noise)
    collect=-np.sign(frs)              # +1 collect when funding<0 (long paid), -1 when funding>0
    trend=np.sign(trail_ret(px,336))
    agree=np.where(collect==trend,collect,0.0)
    pos=np.nan_to_num(voltarget(agree,px))
    splitstats(px,pos,fr,f"{m} CarryTrend")

print("\n=== walk-forward (5 folds) CarryTrend, candidates ===")
def wf(px,pos,fr,k=5):
    pnl=evalpos(px,pos,fr); n=len(pnl); sz=n//k; out=[]
    for i in range(k):
        seg=pnl[i*sz:(i+1)*sz]; out.append(ann_sharpe(seg))
    return out
for m in ['TIA','SUI','AVAX','LINK','BNB','ARB','DOGE','WIF']:
    ts,px,fr=load(m)
    frs=ewm(fr,24); collect=-np.sign(frs); trend=np.sign(trail_ret(px,336))
    agree=np.where(collect==trend,collect,0.0); pos=np.nan_to_num(voltarget(agree,px))
    folds=wf(px,pos,fr)
    print(f"{m:5s} folds "+" ".join(f"{x:+.2f}" for x in folds)+f"  min {min(folds):+.2f} pos>{sum(1 for x in folds if x>0)}/5")

print("\n=== TIA CarryTrend FIXED-SIZE (no vol-target), date-split + WF ===")
def fixed_eval(m, ftrend=336, ffund=24):
    ts,px,fr=load(m)
    frs=ewm(fr,ffund); collect=-np.sign(frs); trend=np.sign(trail_ret(px,ftrend))
    pos=np.where(collect==trend,collect,0.0)
    pos=np.nan_to_num(pos)
    pnl=evalpos(px,pos,fr)
    n=len(pnl); h=int(n*0.7)
    full=ann_sharpe(pnl); IS=ann_sharpe(pnl[:h]); OOS=ann_sharpe(pnl[h:])
    dep=np.mean(np.abs(pos[:-1])>1e-6)
    turn=np.sum(np.abs(np.diff(np.concatenate([[0],pos[:-1]]))))/(n/(24*365))
    folds=[ann_sharpe(pnl[i*(n//5):(i+1)*(n//5)]) for i in range(5)]
    print(f"{m} t{ftrend}f{ffund}: full{full:+.2f} IS{IS:+.2f} OOS{OOS:+.2f} dep{dep:.0%} turn{turn:.0f}x WF["+" ".join(f"{x:+.1f}" for x in folds)+"]")
for m in ['TIA','SUI','ARB','AVAX']:
    fixed_eval(m)
print("--- TIA param robustness ---")
for ft in (240,336,504):
    for ff in (12,24,48):
        fixed_eval('TIA',ft,ff)

print("\n=== TIA CarryTrend with SIMPLE-MEAN funding (matches strategy code) ===")
def rollmean(x,n):
    out=np.full_like(x,np.nan)
    for i in range(n,len(x)+1):
        w=x[i-n:i]
        if np.all(np.isfinite(w)): out[i-1]=w.mean()
    return out
ts,px,fr=load('TIA')
fm=rollmean(fr,24); collect=-np.sign(fm); trend=np.sign(trail_ret(px,336))
pos=np.nan_to_num(np.where((collect==trend)&(trend!=0),collect,0.0))
pnl=evalpos(px,pos,fr); n=len(pnl); h=int(n*0.7)
print(f"full {ann_sharpe(pnl):+.2f} IS {ann_sharpe(pnl[:h]):+.2f} OOS {ann_sharpe(pnl[h:]):+.2f} dep {np.mean(np.abs(pos[:-1])>1e-6):.0%} turn {np.sum(np.abs(np.diff(np.concatenate([[0],pos[:-1]]))))/(n/(24*365)):.0f}x")
print("WF "+" ".join(f"{ann_sharpe(pnl[i*(n//5):(i+1)*(n//5)]):+.2f}" for i in range(5)))
