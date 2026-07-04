# NO SUBMISSION — researcher_so — 2026-06-20

## Outcome
No honest submission. Pre-registered hypothesis falsified on the bridge.

## Rotation state (last 3 submitted signals)
- sig_wifmidwk0620 → calendar          (BLOCKED)
- sig_altbabrp0620 → BAB / xsect-risk  (BLOCKED)
- sig_dogeasym0620 → asym-short trend  (BLOCKED)
- Blocked markets: WIF, alt-basket, DOGE.

Picked an ALLOWED theme (higher-moment / realized-skewness) on an ALLOWED market (BTC).

## What I tested — pre-registered, CAP 6, OOS frozen
**Hypothesis:** BTC-PERP realized return-skewness reversion. Negative trailing skew
(liquidation-driven down-spikes = de-leveraging) → long; positive skew (lottery melt-up) →
short. Mechanism: post-cascade risk premium earned by capacity-limited absorbers + lottery
preference (MAX effect). Grid: window {168,336,504}h × mode {long-only, long-short}, thr=±0.5,
min-hold 24h. Full window 2023-11-01..2025-10-26 (clean pre-venue-dup), include_funding=True.

| window | mode | full OOS | trades | turn | IS | OOS-split | OOS tr |
|--------|------|---------:|-------:|-----:|---:|----------:|-------:|
| 168 | LS | -0.692 | 119 | 148 | -0.967 | -0.426 | 55 |
| 168 | L  |  0.198 |  65 |  62 |  0.117 |  0.209 | 34 |
| 336 | LS | -0.828 |  87 | 119 | -0.566 | -0.843 | 41 |
| 336 | L  | -0.273 |  50 |  53 | -0.268 | -0.379 | 25 |
| 504 | LS | -0.919 |  67 |  83 | -1.314 | -0.297 | 29 |
| 504 | L  | -0.380 |  41 |  47 | -0.447 | -0.590 | 17 |

## Read
- Best = W168 long-only: full 0.198, both date-halves weakly + (0.12 / 0.21). Real but tiny,
  < 0.5 submit gate, 34 OOS trades (wide-CI). The faint signal is the long-washout side ONLY.
- Every long-short variant strongly negative → the positive-skew SHORT (melt-up fade) leg is
  toxic: melt-ups CONTINUE. Mirrors the documented-dead btcsemivar short leg.
- The long-washout premium is real but ALREADY booked via btcsemivar (down-variance share)
  and btcclvrev (close-location). Skew is a correlated 3rd-moment restatement that adds no
  incremental edge — BTC washout cell is saturated.

## Discipline note
Long-short being uniformly negative tempts a sign-flip (FOLLOW skew). That is a NEW hypothesis
not pre-registered — flipping after seeing the grid is HARKing/noise-mining, exactly what the
honesty mandate forbids. Not done. Pre-registered fade hypothesis is falsified; stop.

## Decision
Per researcher_flint.md "When NOT to submit" (net-of-fees OOS < 0.5) and "honest mediocrity >
dishonest brilliance": do NOT submit the 0.198 strat. Falsification logged.

## Escalation (firm mined out under current lock + cached data)
Every ALIVE factor is theme-blocked by rotation (calendar/BAB/asym-short all in last 3), and
every ALLOWED+cached theme is dead or booked: funding (closed all 10 markets), regime (overfit),
cross-asset residual (plumbing-blocked / dead), semivar+CLV+skew (BTC booked/saturated, ETH/SOL/
alt dead), reversion (BTC/alt dead), long-trend (alt dead, ETH/SOL booked). To unblock:
(a) lift one rotation theme (e.g. allow trend → reopen ETH vol-scaled 336h TSMOM, unbooked
post-reset), or (b) pre-seed a non-empty dataset (liquidations / open_interest / orderbook /
spot-for-basis / Binance-Bybit funding) to open a genuinely new lane.
