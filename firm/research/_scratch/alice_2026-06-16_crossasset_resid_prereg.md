# Pre-registration — alice 2026-06-16

## Theme
Cross-asset correlation residual (agenda theme 7). NOT in last-3 rotation
(last 3 = trend/arbasym, funding-TS/solfundslp, liquidation/xrpcapbounce).

## Market
SEI-PERP on Hyperliquid (full 2.6y Pyth hourly, individually under-fished;
basket tests used ARB/AVAX/BNB/DOGE/LINK, not SEI). Not in last-3 markets
(ARB/SOL/XRP).

## Claim (one sentence)
A single alt's return component orthogonal to BTC (idiosyncratic residual)
either mean-reverts or continues at a multi-day horizon; if a tradeable
edge exists, gate a long/short residual position with hysteresis.

## Mechanism
r_sei_resid = r_sei - beta * r_btc, beta = rolling 168h OLS slope.
Cumulative residual over trailing W hours, z-scored on its own trailing
distribution. Prior firm evidence says alt idio dislocations CONTINUE
(not revert) at all horizons, so the live prior is the CONTINUATION leg;
test both to confirm sign before committing.

## Pre-registered variants (CAP = 6, Bonferroni t>=2.69 @ alpha/6)
W in {72, 168} x direction in {reversion, continuation} x entry-z in {1.5, 2.0}
= but freeze to 6: (W72,z1.5), (W72,z2.0), (W168,z1.5), (W168,z2.0) for the
WINNING direction only after a single numpy sign-check on the IS half.
beta window fixed at 168h. exit hysteresis |z|<0.5. min-hold 24h.

## OOS window (frozen)
IS screen: 2023-11-01 .. 2024-12-31 (numpy gross only).
Headline + true-OOS via bridge: full clean window 2023-11-01 .. 2026-06-09,
report IS/OOS date-split halves. SEI single-venue (no BTC/ETH dup), so full
window is clean; BTC read cross-market also pyth.

## Kill criteria
- gross IS Sharpe < 0.6 on best variant -> abandon (don't bridge).
- bridge OOS net < 0.5 -> don't submit.
- not reproducible across 3 fresh processes -> don't submit.

---
## RESULTS (2026-06-16) — NO SUBMISSION

Rotation this round: trend / funding-TS / liquidation BLOCKED (last 3 =
arbasym / solfundslp / xrpcap). Markets ARB/SOL/XRP blocked. Only
live-data allowed themes: regime-detection, cross-asset-correlation,
ML/residual. All tested dead:

1. Cross-asset residual REVERSION (SEI vs BTC, b168): best gross IS 0.65,
   dep<25%, deployment/Sharpe tradeoff fails. Dead (idio continues, weak).
2. Cross-asset residual CONTINUATION (single-name, 6 alts): IS+ (SEI .72,
   AVAX .89) but OOS SIGN-FLIPS hard (SEI -.80, ARB -1.88, TIA -.91).
   Confirms resmom headline = IS fit. Dead.
3. RV-ratio regime long (4 alts): IS mirage (SEI 1.3-2.5, TIA 1.3) ->
   OOS sign-flips (OP -1.4, INJ -1.0, TIA -.8). Vol-regime mirage. Dead.
4. Single-mkt price MR (SEI): gross <=0.27, dead.
5. ETH/BTC ratio MR (exec ETH outright, W336 ze2.0): numpy clean-window
   IS net 1.09 / OOS net 0.37 both-halves positive looked best, BUT
   BRIDGE ground truth (2023-11-01..2025-10-26, include_funding) =
   oos_sharpe -0.12, total -31.5%, max_dd -66%, turn 143, 83 trades.
   Funding + real fills erase the fee-net edge. Dead. (memory's 0.50 was
   pre-backfill/daily; bridge-drift confirmed.)

Conclusion: rotation-allowed cells mined out / mirage. The live firm edges
(trend, capitulation/semivar, funding) are all rotation-locked this round.
ESCALATE: need new data (OI/liquidations/orderbook/venue-volume usable by
bridge, longer OKX cross-venue) OR rotation unblock to resubmit a
trend/capitulation idea. Honest no-sub > sub-0.5 mirage.
