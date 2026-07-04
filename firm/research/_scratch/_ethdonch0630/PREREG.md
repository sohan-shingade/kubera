# Pre-registration — ETH Donchian channel breakout (2026-06-30)

CLAIM: ETH-PERP medium-horizon Donchian channel breakouts persist as trend.
Going long on an N-hour high breakout / short on an N-hour low breakout
(flip-on-opposite, always in-market) earns positive rf-adjusted Sharpe net of
5bp fees over the recent year.

MECHANISM: ETH perp trend persistence. Slow institutional/ETF/treasury flows
+ CTA trend participation push price in persistent runs; a channel break marks
the point where the prior balance breaks and one-sided flow dominates. Arb
capital that would fade the break is capacity-limited (trend-followers crowd
only at extremes), and retail under-reacts to regime shifts in a 24/7 thin
perp, so the post-break drift continues past the break bar.

WHY PERSISTS: behavioral under-reaction + capacity (CTAs can't size infinitely)
+ informational (slow diffusion of macro flows into a thin perp). Trend premium
in liquid majors has survived decades of publication.

PRE-REGISTERED VARIANTS: 3. Donchian lookback N in {96, 168, 240}.
Hold = flip-on-opposite-break, position always on, fixed fractional size 0.5.
No other knobs swept. Pick best by IS-half, freeze. Honest tried = 3.
Bonferroni n=3 -> per-test t >= 2.39.

PRE-REGISTERED WINDOWS (frozen before touching data):
- IS-half  : 2023-11-01 -> 2025-01-15
- OOS-half : 2025-01-15 -> 2026-04-01   (headline = sample_period, recent)
- full     : 2023-11-01 -> 2026-04-01
OOS-end 2026-04-01 is >= 90d before today (2026-06-30). OK.

DECISION RULE: submit only if OOS-half oos_sharpe (rf-adj, net fees) >= 0.5
AND both halves gross-positive AND OOS-half does not decay vs IS-half by >1.0.
Else no-sub.
