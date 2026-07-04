# Pre-registration — so — 2026-06-17

## Theme
Realized-**volatility** term-structure (NOT funding term-structure). Absent from
the dead-cell record; only funding term-structure has been mined. Maps loosely to
agenda #6 (regime) / #2-flavoured (vol risk premium). Not calendar, not trend-short,
not funding-carry. Market: BTC-PERP (allowed; ETH/ARB blocked by rotation). BTC
semivar is booked (downside-share); this is a DIFFERENT statistic (level ratio of
short vs long realized vol), so not a mechanism dup.

## Claim (one sentence)
When short-window realized volatility on BTC spikes far above its long-window
baseline (a backwardated vol term-structure, ratio >> 1), forward 24h returns carry
a positive risk premium — the post-stress vol-risk-premium / rebound — so go LONG;
flat otherwise.

## Mechanism
A short/long realized-vol ratio >> 1 marks an acute deleveraging shock: forced
taker selling by liquidated levered longs + market-makers (HLP, Wintermute) widening
to clear inventory drives realized vol up over hours while the long-horizon baseline
lags. Liquidity providers who absorb that flow demand a premium for warehousing risk
into the stress; that premium is paid out as a positive drift over the following ~24h
as vol mean-reverts and the forced-seller cohort completes. Distinct from downside-
semivariance (share of variance that is down) — this is the LEVEL ratio, fires on
both up- and down-vol spikes.

## Why it persists (capacity/behavioral)
Capacity-constrained liquidity provision: the desks that can warehouse a vol shock
are few and balance-sheet-limited, so the premium is not arbed away — it scales with
shock size, not with how many people know about it. Behavioral overlay: retail
deleverages into the spike (panic), reinforcing the over-shoot that the premium pays
to correct.

## Pre-registered variants — CAP 8 (Bonferroni t>=2.71 @ n=8)
short_window in {48, 72} h
long_window  in {336, 720} h
ratio_thr    in {1.3, 1.6}
=> 2 x 2 x 2 = 8 variants. Hold = 24h min, long-only, gross 1.0. NO sliding beyond this.

## OOS window — FROZEN before data
Full bridge window 2023-11-01 -> 2026-03-15 (end >= 90d before today 2026-06-17).
Honest split: IS 2023-11-01..2025-03-15, true holdout 2025-03-15..2026-03-15.
Select the single best-IS variant, run holdout ONCE.

## Kill rules
- If best IS variant net Sharpe < 0.5 on bridge -> NO SUBMIT.
- If trades < 50 over window or deployment < 0.30 -> NO SUBMIT.
- If holdout sign-flips negative -> NO SUBMIT.
- If dd worse than -40% even after viable-resize logic -> disclose / reconsider.
