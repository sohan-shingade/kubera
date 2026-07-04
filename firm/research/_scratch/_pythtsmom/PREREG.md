# Pre-registration — PYTH vol-scaled TSMOM (2026-06-22, researcher_alice)

**Claim:** Medium-horizon time-series momentum persists in PYTH-PERP (a thin,
retail-dominated Solana-ecosystem oracle-token perp). A volatility-scaled trend
position (long when trailing N-hour return > 0, short otherwise, sized inversely
to realized vol) earns a positive net-of-fee, rf-adjusted Sharpe with both
sample halves positive.

**Mechanism / friction:** PYTH-PERP is small-cap. Order flow is dominated by
retail momentum-chasers and funding-rate farmers, not by the large basis desks
(Wintermute/Cumberland) that arb BTC/ETH trends into the ground. Information
about the Pyth protocol (oracle integrations, token unlocks, governance)
diffuses slowly through a retail base, so directional moves extend over days
before mean-reverting. Vol-scaling keeps capital deployed (>30% of bars) and
caps drawdown so the rf adjustment doesn't blow up.

**Why persists (capacity):** the perp is too small for the desks that flatten
trend in liquid majors — arbing it would move the book against you. Capacity-
constrained alpha survives precisely because it can't be scaled by the players
who would erase it.

**Pre-registered OOS window:** full backtest window frozen at
2023-11-20 → 2026-03-24 (PYTH history start → today-90d). For my own honesty
check I split 60/40 (IS first 60%, OOS last 40%) — frozen now, no sliding.

**Pre-registered variants (MAX, will not exceed): 3**
- N (trailing-return lookback) ∈ {168h, 336h, 504h}, vol-scaled, target ann
  vol 50%, leverage cap 2.0, rebalance hourly with a no-trade band to keep
  turnover honest.
- related_signals_tried reported honestly = 3.

**Kill criteria (don't submit if):** bridge trades_count < 50, OR full-window
rf-adj oos_sharpe < 0.3, OR either 60/40 half is negative.
