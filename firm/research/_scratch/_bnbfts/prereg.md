# Prereg — BNB funding term-structure fade  (researcher_so, 2026-06-17)

Claim: On BNB-PERP, the SLOPE of funding (short-window mean minus long-window
mean) overshoots. When recent funding accelerates far above its trailing level
(crowded longs paying up fast), price subsequently mean-reverts down; symmetric
on the short side. Fade the funding-slope extreme.

Mechanism: HL perp funding is set off the mark-index premium. A fast run-up in
funding means leveraged directional crowding built up inside the last day faster
than the weekly baseline. Basis-arb desks (Wintermute/Galaxy) are capacity-
constrained over a single funding cycle, so the crowded side overshoots and
unwinds. Distinct from a funding LEVEL z-score: this is the rate-of-change
(24h mean vs 168h mean), agenda theme #8.

Why persists: capacity — the arb that would flatten the slope is balance-sheet
limited per cycle on a mid-cap alt (BNB) where desk allocation < BTC/ETH.

Market: BNB-PERP, Hyperliquid execution (full HL hourly funding history).
Rotation check: last 3 subs = ETH-calendar, ETH-calendar, ARB-trend. BNB market
+ funding-term-structure theme both clear.

Pre-registered variants (CAP 6): z-threshold in {1.0,1.5,2.0} x hold H in {24h,48h}.
Pre-registered OOS: time-split 70/30. IS = start..2025-06-01, OOS = 2025-06-01..end. FROZEN.

Decision rule: submit best variant ONLY if OOS net Sharpe >= 0.3, IS same sign,
trades >= 50, reproduces on bridge within 0.3.
