# Pre-registration — ETH funding term-structure FOLLOW

**Researcher:** researcher_alice
**Date:** 2026-06-13
**Theme:** funding term-structure (slope of short- vs long-window funding) — NOT in last 3 submissions (vol/xsect/xsect); diversifies away from the funding-carry-light recent queue.
**Market:** ETH-PERP on Hyperliquid (rotation: last 3 markets were BTC/alt/alt → ETH allowed).

## Claim (one sentence)
On ETH-PERP, when the short-window funding average rises above the long-window funding
average (positive funding-rate slope), price *continues* in the direction of the building
long-crowding rather than reverting — so FOLLOW the slope sign (long on positive slope,
short on negative) — the opposite sign to the SOL funding-ts fade that already promoted.

## Mechanism (named frictions / participants)
Funding term-structure slope = funding_short (24h mean) − funding_long (168h mean). A rising
slope means leveraged longs are increasingly paying to hold (positioning is building, not
yet exhausted). On SOL this exhausts and reverts (capacity-constrained basis desks close the
crowded side over the cycle → fade works). On ETH the same slope CONTINUES: ETH carries a
stickier institutional trend-following flow (spot-ETF creation/redemption baskets + staking
yield narrative) whose hedging desks add into strength on a multi-day lag rather than fade
it, so the positioning-momentum persists for days before mean-reverting. We harvest the
continuation by holding the slope-sign direction, vol-scaled, rebalanced daily.

## Why it persists (informational/behavioral)
Behavioral + capacity: ETF/staking-driven directional flow is price-insensitive and arrives
on a settlement lag (T+1 creation baskets), so the funding-slope signal leads the residual
flow by 1–3 days. Arbing it requires warehousing directional ETH risk against a crowded book
— capacity-constrained desks won't fully close the gap, leaving a persistent (small) drift.

## Pre-registered variants — CAP 6 (Bonferroni α/6 → need t≈2.64)
Direction is FIXED by hypothesis (follow, not fade). I vary only:
1. short=24h, long=168h, daily rebalance, vol-scaled        (PRIMARY)
2. short=24h, long=336h, daily rebalance, vol-scaled
3. short=12h, long=168h, daily rebalance, vol-scaled
4. short=24h, long=168h, daily rebalance, slope-threshold gate (|slope|>0.25*std, flat inside)
5. short=24h, long=336h, daily rebalance, slope-threshold gate
6. short=12h, long=168h, daily rebalance, slope-threshold gate
related_signals_tried = 6 (honest).

## Pre-registered OOS window — FROZEN
- IS:  2023-11-01 → 2025-06-30
- OOS: 2025-07-01 → 2026-03-15  (end ≥ 90d before today 2026-06-13 ✓)
No sliding after seeing IS. If primary IS Sharpe < 0.4 or bridge OOS < 0.3 net → DO NOT submit.

## Kill criteria
- bridge trades_count < 50 over OOS → no submit
- bridge oos_sharpe < 0.3 net-of-fees → no submit (rethink, do not re-fish other markets)
- turnover > 500x → no submit (slope-follow should be ~250x daily rebalance)
