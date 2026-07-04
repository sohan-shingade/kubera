# Pre-registration #2 — Vol-scaled flush reversion, fresh-name screen (2026-06-24)

PREREG #1 (low-vol-gated symmetric reversion) ABANDONED: bridge net Sharpe
negative on ETH/AVAX/BNB (gross also negative on AVAX/BNB). In compression alt
deviations CONTINUE not revert (that space is booked: EthLowVolBreakoutCont owns
low-vol continuation; SOL/LINK own high-vol flush). Honest no-go, not submitted.

## Claim
The vol-scaled liquidation-flush bounce (the APPROVED LinkFlushReversion
mechanism: long after a 48h drawdown <= -1.5*sigma_48h) pays on a liquid name NOT
yet in the book. Screen the EXACT approved params across fresh names; submit the
single best both-halves-positive name with >=50 full-window trades.

## Mechanism
Forced, price-insensitive long-liquidation flow on Hyperliquid overshoots fair
value in a thin perp book during a cascade; once the over-levered long cohort is
flushed the marginal forced seller vanishes and price snaps back as HLP/passive
dip-buyers re-enter. Vol-NORMALIZED trigger (k*sigma) so one param spans regimes.

## Why persists
Capacity/behavioral: liquidity providers warehousing a forced cascade demand a
premium; the bounce is paid to whoever absorbs price-insensitive flow. Not arbed
because cascade timing is uncertain and inventory risk is real.

## FIXED params (NO search — copied verbatim from approved sig_linkflush622)
lookback=48h, vol_window=168h, k=1.5*sigma, hold=48h, gross_frac=0.50, long-only.
ONLY the market varies. related_signals_tried = number of names screened.

## Pre-registered screen set (cap 10)
Markets: ETH, XRP, TIA, ARB, INJ  (5 names; none booked for flush).
Decision: submit the ONE with BOTH halves net-positive AND >=50 full-window
trades AND lowest market-beta-cascade overlap to the SOL/LINK flush book.

## Frozen windows
Full: 2023-11-01 .. 2026-03-26 (end >=90d before today).
IS half 2023-11-01..2025-01-15 ; OOS half 2025-01-15..2026-03-26.
DO NOT SUBMIT if best name has either half negative, <50 trades, or full net<0.5.
