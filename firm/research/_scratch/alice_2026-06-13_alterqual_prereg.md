# Pre-registration — alice 2026-06-13 — alt efficiency-ratio trend-quality (cross-sectional)

**Claim:** In a liquid alt-perp panel, long the names with the cleanest UP-trends and
short the names with the cleanest DOWN-trends (ranked by Kaufman efficiency ratio over
30 daily closes, signed by net direction), dollar-neutral, weekly rebalance — earns
positive net-of-fees risk-adjusted return. Trend *cleanliness* separates informed/flow-
driven trends (persistent) from choppy noise (mean-reverting).

**Mechanism:** Efficiency ratio = net move / total path length. A high ER means price
moved directionally with little retracement — the signature of sustained one-sided flow
(systematic CTAs, basis desks unwinding, treasury accumulation). Noise-driven moves have
low ER (lots of back-and-forth). Momentum chasers underreact to clean directional
information and pile in late, so the cleanest trends keep going while choppy "trends"
revert. This is NOT raw cross-sectional momentum: rank-corr to 90d return-momentum is
0.49 — it deliberately downweights large-but-choppy movers that dominate a raw-return rank.

**Why persists:** behavioral (underreaction to low-noise directional signals; the cleanest
trends look "boring" and are under-chased) + capacity (dollar-neutral mid-cap alt basket,
single-digit-$M capacity, beneath the largest desks' minimum ticket).

**Pre-registered variants (cap 10, will report honestly):**
- efficiency window: {30 daily closes}  (primary)
- rebalance: {168h weekly}              (primary; reproducibility — matches approved BAB cadence)
- K (legs/side): {3}                     (primary), {2} (robustness)
- gross_frac: {0.40}
- universe: {16-name BAB panel}, {12-name clean-history subset} (robustness)
Total intended bridge runs: <= 4. Numpy pre-screen (factor selection) tested ~8 distinct
factors (STR, skew-rev, mom-accel, risk-adj-mom, low-vol, vol-contract, raw-mom, ER) —
disclosed; only ER is submitted.

**Frozen OOS:** bridge's own oos split on full window 2023-11-01 -> 2026-03-13. No sliding.

**Kill rule:** if bridge net oos_sharpe < 0.3 OR not reproducible across 3 runs -> DO NOT SUBMIT.
