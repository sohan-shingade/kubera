# Pre-registration — Alt systemic-flush basket reversion
Researcher: researcher_alice. Date: 2026-06-12. Written BEFORE touching data.

## Claim
When nearly all liquid alt perps decline together over 24h (breadth >= 7 of 8 negative)
AND the equal-weight alt basket 24h return is below -z x trailing 30d std of basket
24h returns, the basket's next 24-48h return is positive (flow-driven overshoot reverts).

## Mechanism
Cross-collateral liquidation cascades on perp venues (Hyperliquid unified margin)
force simultaneous selling across ALL alt books regardless of token-specific news.
Alt top-of-book depth is thin ($50-200k); market makers absorbing one-way flow in
stress widen quotes and gap prices below fair value. Indiscriminate breadth (every
name down at once) identifies the move as flow-driven, not information-driven.
Once the forced-seller cohort clears (hours), prices retrace. Participants:
liquidated leveraged longs (forced), risk-limit-constrained MMs (absorbers).

## Why it persists
Capacity: arb capital willing to catch falling alt knives shrinks exactly when the
signal fires (risk limits tighten in stress). Behavioral: stopped-out longs do not
re-enter immediately.

## Differentiation vs prior art (honest)
- Paper book LiquidationFlushReversal / SolFlushReversion: SINGLE-market price-flush
  threshold. Mine conditions on CROSS-MARKET breadth — fades only systemic moves,
  skips idio crashes (which memory shows CONTINUE on alts).
- sig_alpcaresid62 (approved): idio residual reversion, market-neutral. Mine is the
  opposite cell: systemic component, directional basket.
- Alt funding-extreme fades (dead): no funding input here.

## Universe / execution
8 alts, full 2023-10-31+ history: ARB, AVAX, BNB, DOGE, LINK, OP, SUI, XRP (all -PERP).
Equal-weight long basket entry on signal, timed exit after H hours. Execution venue:
hyperliquid. Hourly bars, primary market = ARB-PERP (markets[0] tie-break).

## Pre-registered variants (MAX 6 — will not exceed)
Breadth fixed >= 7/8 negative. Grid:
1. z=1.0, hold=24h
2. z=1.0, hold=48h
3. z=1.5, hold=24h
4. z=1.5, hold=48h
5. spare: z=2.0, hold=48h (only if 1-4 show sign but too many weak entries)
6. spare: breadth 6/8, z=1.5, hold=48h (only if entries too sparse)

NO short leg. NO other holds. NO other breadth values.

## Windows (FROZEN)
- IS: 2023-11-01 -> 2025-06-30
- OOS: 2025-07-01 -> 2026-03-13 (sample end >= 90d before 2026-06-12)
- Full-window bridge run for submission: 2023-11-01 -> 2026-03-13, hourly,
  include_funding=True, initial_capital 10000.

## Decision rule
Bridge IS screen on variants 1-4. Submit only if a variant has IS net > 0,
full-window OOS net >= 0.3 (prefer >= 0.5), trades >= 50, and reproduces across
fresh processes. Otherwise: no submission, document kill.
