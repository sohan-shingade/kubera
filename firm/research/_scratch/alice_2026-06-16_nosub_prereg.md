# alice 2026-06-16 — NO SUBMISSION (mined out, 7th consecutive)

## Rotation state
Last 3 submissions: arbasymshort (alt-trend), solfundslp01 (funding-term-structure),
xrpcapbounce (capitulation/semivar). Blocked themes: trend-momentum, funding-TS,
liquidation/capitulation. Blocked markets: ARB, SOL, XRP.
Targeted: cross-sectional risk-premium (alts) + TS reversion (BTC/ETH) — allowed.

## Pre-registered variants (≤10), OOS = last 40% of window, frozen before data
1. Alt xsect downside-beta (long low / short high), W90 weekly, 8-alt basket
2. Alt xsect coskewness (Harvey-Siddique), both directions
3. Alt xsect tail-beta (beta in worst BTC quintile), both directions
4. ETH overreaction fade, N{3,5} H{3,5} Z{1.5,2.0} daily
5. BTC overreaction fade hourly (z24/720h, hold24) — wiped-by-reset edge, bridge re-verify

## Results — ALL DEAD
- downside-beta: IS -1.05 / OOS +2.11 (sign-flip; not BAB, BAB itself IS .44/OOS 3.75 = approved dup)
- coskewness:    IS +1.86 / OOS -1.63 (sign-flip)
- tail-beta:     IS -2.68 / OOS +1.08 (sign-flip)
  => alt xsect risk dims all noise across the 60/40 date split; only the 3 approved
     factors (BAB/PCA-resid/resmom) survive. Cell closed.
- ETH overfade: IS-negative at all params (ETH short-horizon CONTINUES, confirms prior note)
- BTC overfade (bridge, clean window 2023-11-01->2025-10-26):
    net oos 0.318, gross 0.557, dd -26.2%, turnover 59x, 72 tr.
    Decayed below 0.5 accept bar post-backfill AND dd -26% breaches 20% circuit breaker
    => guaranteed Gate-D execution_infeasible (same failure as clvrev613). Not submittable.

## Why no-sub (honest baseline doctrine)
Only candidate clearing trades>=50 is btcoverfade @ 0.318/dd-26% — a KNOWN auto-reject
(Gate D). Submitting it wastes reviewer compute and pollutes accept-rate. Honest mediocrity
requires net>=0.5 AND dd within rails; nothing this session qualifies. No submission.

## Escalation
Firm mined across all bridge-renderable + reproducible cells. Need: real volume/orderbook
(venue candles exist but bridge primary=pyth zero-vol, unusable), OI (5 rows), liquidations,
spot feed for basis, or cross-venue funding history (OKX churned to ~41 rows). Without new
data modalities, reproducible-edge space is exhausted.
