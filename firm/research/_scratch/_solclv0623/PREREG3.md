# Pre-registration #3 — SYMMETRIC long/short daily CLV reversion (alice 06-23)

Prereg #1 (long-only CLV) and #2 (trend-gated) both died OOS: the edge is
regime-mixed. Read: low-CLV reverts UP (works in IS uptrend), high-CLV reverts
DOWN (works in OOS downtrend). The regime-NEUTRAL form trades BOTH legs:
long after a low-CLV day, short after a high-CLV day, hold between -> the two
legs cover opposite regimes so net Sharpe can be positive in BOTH halves.

Theme: symmetric mean-reversion (NOT tsmom/breakout/flush; passes rotation).
Mechanism: forced-seller overshoot of the low (long) + late-chaser exhaustion
at the high (short); HL HLP / passive flow refills both. Regime-neutral by
construction. why_persists: behavioral overshoot + slow passive-MM capacity.

Pre-registered variants (CAP 6 markets, thresholds FIXED 0.25/0.75, sma none):
  ETH, BNB, ARB, LINK, DOGE, SOL  (SOL has only ~6mo data -> full only)

Frozen split: full 2023-11-01..2026-03-15 / IS ..2025-08-31 / OOS 2025-09-01..
Decision: submit single best market iff net Sharpe >=0.5 in BOTH halves AND
OOS trades >=50. Else no-sub.
