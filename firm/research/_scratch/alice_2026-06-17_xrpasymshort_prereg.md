# Pre-registration — alice 2026-06-17 — XRP asymmetric short-trend

## Claim (one sentence)
Shorting XRP-PERP when it breaks below its trailing N-day low (and covering on
reclaim of a shorter high) earns a positive net-of-fees rf-adjusted Sharpe,
because XRP's unusually large retail-long, high-leverage holder base makes its
downtrends deleveraging-driven and funding-aided (persistent), while the
symmetric long leg is funding-taxed and dies.

## Mechanism (named frictions / participants)
- XRP perp open interest skews heavily retail-long (the "XRP army" + ETF-listing
  speculation cohort). HL liquidation engine force-sells this levered-long
  inventory on downside breaks; HLP + Wintermute absorb but reprice lower.
- In downtrends, longs PAY funding (perp trades at premium even as price falls,
  classic retail-long crowding) → a short EARNS funding while riding the trend.
- Asymmetry: same structure LONG is killed because uptrend longs pay funding and
  the breakout-long pays the crowded side. Edge concentrates on the SHORT leg.

## Why it persists (behavioral + capacity)
Behavioral: retail XRP longs hold/average-down through drawdowns (disposition
effect + narrative conviction), so deleveraging is forced (liquidation) not
voluntary → the downtrend overshoots. Capacity: the edge is small-cap relative to
XRP's depth; arbed shorts are capped by borrow/funding cost asymmetry that the
strategy itself harvests.

## Pre-registered variants (CAP 4, will not exceed)
Donchian entry lookback N (hours) x exit lookback (= N/2):
  - N = 240 (10d), exit 120
  - N = 336 (14d), exit 168
  - N = 480 (20d), exit 240
  - N = 336 with a 1.0x ATR buffer on entry (confirmation filter)
Direction is fixed SHORT-only a priori (not chosen from data). Single market XRP.

## Pre-registered OOS window
Full hourly window 2023-11-01 -> 2026-06-10. Split: IS = first 60%
(~2023-11 -> 2025-06), OOS = last 40% (~2025-06 -> 2026-06). Decision rule:
SUBMIT only if bridge net OOS Sharpe >= 0.5 AND both IS and OOS halves > 0
AND trades_count >= 50 AND reproducible across 3 fresh bridge runs.
include_funding = True (funding is load-bearing to the thesis).

## Kill criteria (no-submit)
- bridge net OOS < 0.5, or IS/OOS sign-flip, or <50 trades, or dd breaches 20% rail
  vs turnover<20 floor (unsatisfiable), or non-reproducible (>0.3 spread).
