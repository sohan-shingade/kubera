# Pre-registration — alice 2026-06-18

## Claim
On ETH-PERP, when the daily close sits in the TOP of its trailing 20-day high/low
range (range-position / Williams %R > enter), forward daily returns continue
positive; a long/flat hysteresis state machine (enter > 0.75, exit < 0.50) that
rides the breakout and steps aside in the lower half of the range earns a
positive risk-adjusted return in BOTH halves of the sample.

## Mechanism
Range-position near the top means price is pressing trailing resistance. In
crypto perps the marginal participant after a fresh N-day high is a momentum/CTA
flow plus short-covering: HLP and resting shorts that sold the prior high get
stopped/squeezed as the level breaks, and trend-followers add. Liquidity at fresh
highs is thin (resting asks lifted), so the same notional moves price further,
producing short-horizon continuation. The friction is the slow re-population of
the resting ask book above a broken level and the convexity of CTA add-rules.

## Why it persists (capacity / behavioral)
Behavioral: breakout continuation is the most-traded discretionary pattern, yet
it persists because the crowd front-runs the level and then stops out on the
first 0.5-range pullback, leaving the residual trend to the patient holder. The
hysteresis (exit only below mid-range, not on a small dip) captures the part the
impatient crowd hands back. Capacity-limited by ETH perp depth at the margin.

## Pre-registered variants (cap 10) — testing exactly 6
N in {20, 30} x (enter,exit) in {(0.80,0.50), (0.75,0.50), (0.80,0.40)} = 6.
Bonferroni n=6 -> per-test t ~ 2.6. Will pick the most regime-BALANCED (IS~OOS),
not the highest OOS. Front-runner: N=20 (0.75,0.50).

## Pre-registered OOS window — FROZEN
Full bridge window 2023-11-01 -> 2026-03-15 (end >= 90d before 2026-06-18).
Bridge auto-splits IS/OOS halves. I will report the bridge oos_sharpe verbatim.

## Theme rotation check
- Last 5 themes: reversion-bounce (LINK), funding-slope (AVAX), trend (BNB),
  calendar (DOGE), calendar (ETH). Market repeats: BNB/AVAX/DOGE/LINK/ETH.
- This = ETH range-position breakout-CONTINUATION, deployed long/flat hysteresis.
  Distinct from booked ETH 168h Donchian L/S (no shorts, daily horizon, deployed
  state machine, no vol-scaling) and from ETH vol-spike trend / eff-weighted-mom.
- Mechanism distinct from all paper-book strategy names.

## Kill criteria (don't submit if)
- bridge OOS net < 0.5
- trades < 50 OR turnover < 20x
- dd > 20%
- either IS or OOS half net-negative (sign flip)
- not reproducible across 3 fresh processes (>0.3 Sharpe drift)
