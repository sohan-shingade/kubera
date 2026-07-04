# Pre-reg — BTC vol-scaled TSMOM — alice 2026-06-13

**Claim:** A vol-scaled time-series momentum rule on BTC-PERP (long when trailing
~2-week return > 0, short when < 0, exposure inversely scaled by realized vol)
earns a net-of-fees OOS Sharpe ≥ 0.5.

**Mechanism:** Trend-following premium. Levered crypto positioning is sticky —
momentum-following CTAs / perp desks add into established trends, and forced
de-risking (margin calls, vol-target funds cutting in high-rv) propagates moves.
Inverse-vol scaling harvests the empirical fact that per-unit-vol momentum payoff
is higher in calm regimes and the crash risk concentrates in high-rv states, so
cutting exposure when rv spikes raises realized Sharpe vs plain TSMOM.

**Why persists (capacity/behavioral):** Behavioral — trend persistence comes from
under-reaction + herding by levered participants; the inverse-vol overlay is a
risk-management convention (vol targeting) that itself creates the flow.
Capacity-limited because the same desks can't all de-risk without moving price.

**Markets:** BTC-PERP on Hyperliquid (Pyth-priced). BTC not used in last 3
submissions (SOL/XRP/ETH were). Mechanism is vol-scaled TSMOM — sibling configs
already survived on ETH (ethvstrnd336 ~1.07) and SOL (soltsmom0531). BTC is the
untested major.

**Pre-registered variants (cap 6, Bonferroni t≈2.45 @ n=6):**
1. L=336h lookback, V=168h vol window  (primary)
2. L=336h, V=336h
3. L=168h, V=168h
4. L=504h, V=336h
5. plain TSMOM (no vol scaling) L=336h  — control
6. cap on inverse-vol = 1.0 vs 1.5 sensitivity on primary

**OOS window (frozen):** full bridge run 2023-11-01 → 2026-03-15 (end ≥90d before
2026-06-13). Bridge splits IS/OOS internally; report bridge oos_sharpe. No sliding.

**Kill rule:** if bridge primary oos_sharpe < 0.3 net or trades < 50 or turnover
> 500x or non-reproducible across 3 runs → DON'T submit.
