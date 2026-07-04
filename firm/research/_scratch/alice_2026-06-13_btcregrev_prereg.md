# Pre-registration — alice 2026-06-13 — BTC regime-gated reversal

## Theme (rotation check)
Agenda **#6 regime detection**. Last 3 submissions: solfundslp (funding term-structure),
xrpcap (semivariance reversion), alethdonch64 (Donchian trend). None is regime-detection.
Market = **BTC-PERP** (last 3 markets were SOL/XRP/ETH → BTC diversifies). Non-funding.

## Claim (one sentence)
BTC short-horizon price overextensions (|24h z-score| large) revert **only when the market
is in a range regime** (low Kaufman efficiency ratio); in trend regimes the same moves are
informational and continue, so a regime-gated fade beats an ungated fade.

## Mechanism (frictions + participants)
In low-efficiency (range) regimes, hourly BTC moves are dominated by stop-runs and
forced-liquidation order flow on HL/OKX perps — non-informational inventory shocks. HL/OKX
market-makers absorb the flow and earn the inventory risk premium as price reverts to the
24h mean once the forced cohort (over-levered retail longs/shorts hit by liquidation engines)
is exhausted. In high-efficiency (trend) regimes the same magnitude move reflects directional
institutional flow / repricing, and fading it loses. The Kaufman efficiency ratio
(|net move| / sum|hourly moves| over 168h) is a causal, trailing-only classifier of which
regime we are in. This is the proven BTC overreaction-fade edge (sig_btcoverfade2, OOS ~0.74-0.96)
with a regime gate added to lift the loser-trades from trend regimes.

## Why it persists
**Capacity + behavioral.** MM inventory balance sheets are finite, so the reversion premium
is not arbed to zero; retail stop/liquidation clustering keeps regenerating the non-informational
flow. The trend/range distinction is behaviorally sticky (regimes persist for days-to-weeks).

## Pre-registered variants — CAP = 4 (Bonferroni: need t≈2.6 at n=4)
Fixed: z-window = 24h, ER-window = 168h, fade only when ER < ER_thr.
Grid (exactly these 4):
1. z_thr=2.0, hold=24h, ER_thr=0.30
2. z_thr=2.5, hold=24h, ER_thr=0.30
3. z_thr=2.0, hold=24h, ER_thr=0.40
4. z_thr=2.5, hold=24h, ER_thr=0.40
Pick the single best by IS net Sharpe; report it + full disclosure of the 4.

## Windows (frozen BEFORE touching data)
- IS:  2023-11-01 → 2025-03-31  (screen / param pick here only)
- OOS: 2025-04-01 → 2026-03-15  (~11.5mo; ends ≥90d before today 2026-06-13)
- Reported `oos_sharpe` = bridge rf-adj Sharpe on the OOS window run. No sliding.

## Data
Clean Pyth hourly BTC-PERP candles (pyth venue, no volume needed, no venue-dup pre-2025-10
but I will run hourly over full window — venue-dup post-2025-10-27 adds 3 extra venue rows/hr;
MUST verify reproducibility on bridge). If dup corrupts, fall back to daily(86400)=clean.

## Kill criteria (don't submit)
- bridge OOS net < 0.5
- trades < 50 over OOS
- IS best variant relies on a single ER_thr that neighbors contradict (noise ridge)
- not reproducible across 3 fresh bridge runs
