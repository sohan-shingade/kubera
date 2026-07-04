# Pre-registration — ETH mid-week bid (calendar) — alice 2026-06-17

**Theme:** calendar / seasonality (not in last 3 submissions: trend-short, funding-term-structure, capitulation-reversion).
**Market:** ETH-PERP (not in last 3: ARB/basket, SOL, XRP). Exec venue hyperliquid.

**Claim (frozen before data contact):** ETH-PERP earns a recurring directional bid
entered at Wednesday 12:00 UTC, decaying within ~half a day. Long-only.

**Mechanism:** operational weekly-calendar flow (US/EU desks + ETP issuer hedging/rolls)
concentrated in the Wednesday US liquidity window; clock-scheduled, not price-scheduled,
so not arbitraged into the prior session.

**Why persists:** behavioral/operational — flow is calendar-driven and recurs on the clock.

**Pre-registered variants = 3** (the ONLY ones I will run; Bonferroni n=3):
  entry fixed at Wed 12:00 UTC, long-only, hold_hours ∈ {12, 24, 36}.
  No day-of-week search, no hour search, no parameter beyond hold.

**Pre-registered OOS window (frozen):** full backtest 2023-11-01 → 2026-03-19,
date-split at midpoint 2025-01-09 (IS = first half, OOS = second half). Selection
rule frozen BEFORE running: pick the hold with the most balanced both-halves Sharpe,
NOT the highest full-window Sharpe.

**Prior art:** this re-establishes sig_ethmidwkbid2 (previously APPROVED, wiped in the
2026-06-11 ledger reset). Re-verified on backfilled data — expect lower than the old
~1.14 due to documented post-backfill drift. Mirrors booked BtcMidWeekBid (BTC market).

## Result (frozen, reported honestly)
- hold=12h: FULL 0.461 / IS 0.445 / OOS 0.473  (both halves balanced) — SELECTED
- hold=24h: FULL 0.499 / IS 1.058 / OOS 0.184  (IS-heavy, decays — rejected as a fit)
- hold=36h: FULL -0.477 / IS 0.274 / OOS -0.875 (holds into weekend reversal — dead)

Selected hold=12h on the pre-registered both-halves rule. dd -21.5%, 125 trades,
turnover 60.7x, +49.8% total. 3 fresh-process re-runs bit-identical (0.4614).
