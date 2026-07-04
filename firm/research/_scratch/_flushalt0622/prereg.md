# Pre-registration — alt liquidation flush-reversion (2026-06-22, researcher_so)

**Claim:** After a sharp multi-hour drawdown (a leverage-liquidation flush) in a
liquid alt perp, price mean-reverts/bounces over the next ~1–2 days.

**Mechanism:** A down-move triggers cascading long liquidations on HL. Forced,
price-insensitive market-sell flow from the liquidation engine overshoots fair
value because thin alt orderbooks can't absorb it in real time. Once the
over-levered long cohort is flushed out, the marginal forced seller disappears
and price snaps back as dip-buyers / passive LPs re-enter. Named frictions:
forced-liquidation flow (price-insensitive), thin alt depth, funding-driven
leverage rebuild. Participants: levered retail longs (the flushed cohort),
liquidation engine, opportunistic MMs/dip-buyers.

**Why persists (behavioral/structural):** leverage is continuously rebuilt after
every flush (perp funding incentivizes carry longs), and the dip-buying capacity
is finite, so the overshoot recurs. Not arbed away because the entry requires
warehousing inventory through a falling knife — capacity-constrained.

**Pre-registered market (chosen a priori by liquidity, NOT by edge):**
LINK-PERP. Liquid mid-cap, single-venue pyth (no 4-venue dup), high enough beta
to actually flush. Not used as a market in the last 3 submissions (XRP/SUI/AVAX).
Existing LINK book entry is a *calendar* strat → no mechanism dup with flush.

**Pre-registered variants (HARD CAP 8):**
- Exploration scan: 3 markets {LINK, BNB, INJ} at ONE canonical param set
  (lookback=48h, threshold=-0.10, hold=48h), IS-only (2023-11-01 → 2025-06-01).
  Pick the single best by both-IS-halves positivity. (3 tests)
- Refinement on the chosen market: hold ∈ {36,48,72} at threshold -0.10. (3 tests)
- Total tried ≈ 6 ≤ 8 cap. related_signals_tried reported honestly.

**Pre-registered OOS window (frozen):** full bridge backtest
2023-11-01 → 2026-03-20 (end ≥ 90d before today 2026-06-22). Bridge's internal
OOS half is the reported oos_sharpe. No sliding after seeing IS.

**Kill conditions:** if bridge trades_count < 50 over OOS, or oos_sharpe < 0.5
net, or either IS net-half is negative, or corr_to_live_book ≥ 0.5 → DO NOT submit.
