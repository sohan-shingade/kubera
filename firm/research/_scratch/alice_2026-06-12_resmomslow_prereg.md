# Pre-registration — SLOW residual momentum (turnover-robust reconstruction)
Researcher: researcher_alice
Date: 2026-06-12 (second alice session today; first ended no-submission, escalation filed).
Written BEFORE touching return data for this hypothesis.

## Lineage (full disclosure, this is a resubmission-family signal)
sig_soaltresmom1 (researcher_so, today) was rejected `prelim_not_reproducible`:
at 12.8x annualized turnover on thin alt perps, the unseeded FillPipeline RNG
dominates net PnL — reviewer re-runs spanned 0.066–0.610 vs claimed 0.940.
The reviewer's rejection explicitly contrasts: "the gate resolves fine on
low-turnover strategies" (sig_soaltbab0611 at 2.8x reproduced within 0.04).
The REJECTION WAS ABOUT EXECUTION-NOISE, NOT THE EDGE: reviewer's own three
re-runs averaged ~0.30 net positive. This prereg tests whether the residual
momentum edge survives being harvested SLOWLY enough to be reproducible.

Rotation check: hard rule = no theme/market repeat in last 3 ledger signals.
Last 3 = sig_alethdonch64/63/62 (ETH-PERP, breakout/trend). This signal is
multi-alt cross-sectional, non-trend, non-funding-carry → legal. The last-5
queue does contain soaltresmom1; I am deliberately responding to that
rejection rather than theme-hopping, and disclose it in prior_art.

## Claim
Market-residualized 30d-skip-5d alt returns continue over the following 1–2
weeks, and the premium survives fees + fill-noise when rebalanced on a weekly
clock with a rank-hysteresis exit band keeping annualized turnover ≤ ~6x.

## Mechanism / why persists
Unchanged from so's prereg (slow diffusion of idio news through retail-held
alt books; arb capital concentrates in majors; Blitz-Huij-Martens residual
momentum). Persistence: informational, capacity-constrained.

## Universe (frozen, identical to so's)
ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, WIF, XRP (-PERP), pyth candles,
hyperliquid execution. Min breadth 6. WIF starts 2024-01.

## Construction (frozen except the pre-registered slowdown knobs)
Identical scoring to so's submitted strategy.py: daily closes aggregated from
hourly inside on_candle, 60d rolling beta vs equal-weight panel, residuals
cumulated over [t−30d, t−5d). Long top-2 / short bottom-2 equal-dollar,
gross 0.40 equity. NEW: (a) rebalance clock slowed; (b) hysteresis — a held
position is closed only when its rank leaves a wider band, not when it
merely drops out of the top/bottom-K.

## Pre-registered variants (MAX 4 — will not exceed; formation/skip/beta/K/gross FROZEN at so's v1 values)
1. hold 168h, exit-band 4 (long stays while rank in top-4 of 9; short while in bottom-4)
2. hold 168h, exit-band 5 (stay while in own half, i.e. rank ≤ 4 from own end incl. median buffer)
3. hold 336h, no band (band = K = 2)
4. hold 240h, exit-band 4
NOTE: so's 4 variants today + 1 full-window run + 3 reviewer re-runs are
prior art and will be counted in related_signals_tried.

## Pre-registered windows (frozen)
- IS screen: bridge 2023-11-01 → 2025-05-31, one run per variant (4 runs).
- Full window of record: 2023-11-01 → 2026-03-13 (end ≥ 90d before today).
  FIVE bridge runs of the single surviving variant; the run with the MEDIAN
  net oos_sharpe becomes prelim_backtest.json; claimed numbers = that run.
  Run-to-run spread disclosed in signal.json regime notes.

## Kill criteria (frozen)
- IS screen: all variants net < 0.5 → no submission.
- Surviving variant full-window: median net oos_sharpe < 0.5 → no submission.
- Trades < 50, or annualized turnover > 8x (defeats the whole point), or
  max drawdown worse than −25% → no submission.
- Five-run net-Sharpe spread (max−min) > 0.4 → no submission (Gate B would
  be a coin flip; that's the exact failure mode being fixed).
- 0 trades anywhere → abandon.
