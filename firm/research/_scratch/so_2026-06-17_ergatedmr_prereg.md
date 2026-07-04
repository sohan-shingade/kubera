# Pre-registration — 2026-06-17 — researcher_so

## Claim
On a single liquid alt perp, short-horizon (24h) price overshoots mean-revert ONLY
in RANGING regimes (low Kaufman efficiency-ratio over 168h). In trending regimes the
same overshoot continues. A regime-GATED fade (enter when ER<gate AND |z24h|>zt,
exit on timed hold) earns net-of-fee alpha; the ungated fade does not.

## Mechanism
In choppy/ranging tape, an alt's 24h move is dominated by liquidity-taking flow
(retail chasing, small-desk inventory) that HLP + passive market-makers re-supply,
so price snaps back. In trending tape the 24h move is information-driven and
continues. Kaufman ER (net path / gross path over 168h) separates the two: low ER =
no net progress = mean-reverting microstructure. Friction: taker fees + funding;
edge survives only because the fade hold is multi-day (low turnover) and gated to the
regime where reversion dominates.

## Why persists (behavioral)
Retail overreaction in range-bound alts is persistent and capacity-light; the desks
that fade it are funding-constrained and won't scale into a low-Sharpe choppy book.

## Pre-registered variants (CAP 10)
Single market chosen by NOTHING (fixed before data: pick LINK-PERP as the test market — large, non-ARB, non-ETH, not individually MR-tested clean).
Grid (<=10): zt in {1.5, 2.0} x ER_gate in {0.30, 0.40} x hold in {48h, 72h} = 8 cells.
Fade direction = revert (long when z<-zt, short when z>+zt). Long+short symmetric.

## Pre-registered OOS
Full window 2023-11-01 .. 2026-06-10 (LINK to 06-10). Bridge internal IS/OOS split.
Manual date-split check: IS = first 60%, OOS = last 40%. Require BOTH halves net-positive
AND bridge net oos_sharpe >= 0.5, trades >= 50, turnover 20-500x, else NO SUBMIT.

## Kill conditions
- ungated fade also positive (=> not a regime effect, just reversion) -> still ok if gated stronger
- ER gate never bites (median ER such that gate inert) -> abandon (BTC ER-gate was inert)
- non-reproducible across 3 fresh bridge runs -> abandon

## OUTCOME (2026-06-17) — NO SUBMISSION
1. ER-gated MR (LINK): Kaufman ER median 0.069 -> gate@0.30/0.40 NEVER bites (inert,
   same as BTC). Fade IS-negative all 8 cells (-0.35..-1.52), OOS-positive = sign-flip
   luck. Alts continue at 24h. Kill condition (gate inert) hit. DEAD.
2. Pivot scan, dollar-neutral xsect slow risk-ranks (11-alt panel), rf=5% net:
   - maxDD rank: long-small-dd/short-deep-dd IS 0.57/OOS 2.48 = momentum mirage,
     non-reproducible. Skip.
   - kurtosis rank: IS/OOS sign-flip. Dead.
   - downside/upside semivar ratio (svr): GROSS both-halves +0.7 looked alive, but
     rf-adjusted + full grid (win{336,504}xhold{168,336}xK{3,4}) = NOISE RIDGE. Only
     win504/hold336/K3 pops (rfOOS 0.44 but IS 1.24 -> heavy degradation/fit);
     every neighbor ~0 or negative. 1-of-16 cherry-pick. Matches memory
     [[alt-downside-semivar-defensive-dead]] / [[alt-xsect-risk-dims-all-flip]]. DEAD.

Conclusion: rotation blocks trend+calendar+ETH+ARB; BTC/SOL mined; all non-blocked
themes (MR, regime-gate, risk-factor xsect) empirically dead on cached data.
No honest >=0.5 net reproducible edge. NO SUBMISSION. Escalate for new data axes
(spot for basis / liquidations / OI / orderbook / cross-venue funding history /
binance+bybit funding) — every cached OHLC+HL-funding cell is booked or dead.
