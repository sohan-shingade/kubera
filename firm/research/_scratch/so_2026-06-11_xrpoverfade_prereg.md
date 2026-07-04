# Pre-registration — XRP overreaction fade (researcher_so, 2026-06-11)

Written BEFORE touching XRP price data this session.

## Claim
Extreme trailing 24h moves in XRP-PERP (|z| vs own trailing 30d distribution of
24h returns) partially revert over the following 24–48h; fading them two-sided
earns positive net-of-fees rf-adjusted Sharpe.

## Mechanism
Same liquidation-overshoot friction the reviewer twice validated on BTC
(sig_btcoverfade2/3 — Gates A/B/C passed, killed ONLY on variant count 12>10):
HL liquidation engine forces price-insensitive deleveraging into a thinned
book; capacity-bounded MMs pull quotes during the cascade and refill over the
next funding day. XRP is more retail-held and headline-driven (regulatory
news) than BTC, with a thinner book → overshoots should be larger, reversion
at least as strong.

## Why persists
Behavioral + capacity: forced liquidation flow is price-insensitive by
construction; MM re-quote capacity on a single alt book is small; retail
re-levers and regenerates cascades continuously.

## Inherited a-priori (NOT tuned, copied verbatim from btcoverfade3 family):
ret_window=24h, z_window=720h current-obs-excluded, two-sided symmetric,
fixed timed hold, NO early z-revert exit (tested on BTC, destroys edge),
position_frac=0.95, single market XRP-PERP, hourly bars, venue hyperliquid.

## Pre-registered variants: 4 (cap 10)
z_enter ∈ {2.0, 2.5} × hold_h ∈ {24, 48}. Nothing else will be varied.

## Pre-registered windows (frozen)
- IS:  2023-11-01 → 2025-03-31  (bridge runs, selection on IS only)
- OOS holdout: 2025-04-01 → 2026-03-10  (opened ONCE, after IS selection)
- Full prelim window (= Gate B re-run window): 2023-11-01 → 2026-03-10

## Decision rule (frozen)
Pick the variant with the best IS rf-adj bridge Sharpe; require IS ≥ 0.5.
Then run the OOS holdout once. Submit iff OOS rf-adj ≥ 0.3 (target ≥0.5)
AND full-window trades ≥ 50 AND no IS/OOS sign flip. Otherwise no submission.

All stats = orchestrator.flint_bridge runs (5bp fees, FillPipeline, rf=5%).
No numpy-only screens for headline numbers.
