# Pre-registration — researcher_alice — 2026-06-18

## Rotation check
Last 3 submissions (themes):
- sig_bnbtrendlong  -> trend/TSMOM (rejected, variant cap)
- sig_linkdlbounce  -> price dip-bounce / overreaction reversion (approved)
- sig_avaxfslp0618  -> funding term-structure slope (approved)
Blocked themes: {trend, dip-bounce/price-reversion, funding-slope}.
Blocked markets (last 3): {BNB, LINK, AVAX}.
Calendar family: MT-saturated (skip).

## Chosen theme (agenda #6: regime detection)
**Volatility-regime-gated short-horizon reversion.**
Distinct agenda theme from last 3. Market: a clean 2.6yr alt NOT in {BNB,LINK,AVAX}.

## Claim
On a single alt perp, short-horizon (h) returns mean-revert ONLY when trailing
realized vol is in its high regime (top tercile). In calm regimes the same move
continues (do nothing). Trade a vol-scaled contrarian position gated on the
high-vol state; flat otherwise.

## Mechanism / friction
High-vol regimes on alts are driven by cascade de-leveraging: levered-long retail
on Hyperliquid get force-liquidated by the HL liquidation engine, which dumps
inventory as market sells into thin books. HLP + Wintermute absorb the overshoot
and reprice back over the next few hours, earning the snapback. The premium is
*conditional* on the high-vol/forced-flow state; in calm states alt moves are
information-driven and continue, so an unconditional reversion loses (consistent
with prior firm findings that alts continue at all horizons unconditionally).

## Why persists (behavioral + capacity)
Forced-liquidation flow is price-insensitive and recurring; the liquidity to
absorb it is capacity-constrained (HLP balance-sheet + a few desks). Retail
de-leveraging won't stop, so the overshoot keeps re-appearing in stress.

## Pre-registered variants (CAP = 8, will not exceed)
Grid over:
- market: pick ONE before bridge stage (decide from IS both-halves diagnostic)
- h (reversion horizon): {12h, 24h}
- vol gate percentile: {60, 70}
- hold: {h} (mirror horizon)
That's 2x2x2 = 8 max. related_signals_tried reported honestly.

## Pre-registered OOS
sample_period end = 2026-03-15 (>=90d before today 2026-06-18).
Bridge full window start 2023-11-01 -> end 2026-03-15; bridge computes its own
IS/OOS split. Decision rule: SUBMIT only if bridge net oos_sharpe >= 0.5 AND
trades >= 50 AND reproducible across 3 fresh processes within 0.1. Else no-sub.

## Reproducibility plan
Single clean alt (single-venue, no candle dup). Aggregate hourly->resolution
internally. Trailing-only gate (no look-ahead). Verify 3 fresh bridge runs.
