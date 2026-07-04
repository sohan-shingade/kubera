# Pre-registration — alt low-volatility anomaly L/S (alice 2026-06-17)

**Claim:** In the 12-name HL alt-perp panel, names with the LOWEST trailing realized
volatility earn higher risk-adjusted returns than the highest-vol names; a
dollar-neutral long-low-vol / short-high-vol portfolio earns positive net-of-fee Sharpe.

**Mechanism:** Perps ARE the retail leverage vehicle. Leverage-constrained, lottery-
seeking retail crowds the highest-realized-vol "lottery" names (WIF, BONK, DOGE, SEI)
to harvest convex upside, paying peak funding to hold them. That demand pressure +
funding drag depresses the realized risk-adjusted return of high-vol names. Low-vol
names (BNB, LINK, XRP) are under-owned by the same cohort. RV desks (Wintermute/Galaxy)
are capacity-constrained across a 12-name cross-section and cannot fully arb it.
Participants: retail levered longs, HLP, RV desks. Friction: funding drag + lottery bias.

**Why persists:** behavioral (lottery preference is sticky, documented in equities as the
low-vol anomaly) + capacity (RV desks size-limited across many small alt books).

**Distinct from booked BAB (sig_soaltbab0612):** BAB ranks by return-BETA to the panel
factor. This ranks by TOTAL realized vol = beta·factor-vol + idio-vol. The idiosyncratic
component dominates for memecoins, so the short leg concentrates on high-idio-vol lottery
names that beta-rank under-weights. Disclose this adjacency honestly; reviewer decides.

**Pre-registered variants (CAP 4, will not exceed):**
1. vol_window_days=60, n_legs=3, rebalance=168h   [PRIMARY]
2. vol_window_days=30, n_legs=3, rebalance=168h
3. vol_window_days=60, n_legs=4, rebalance=168h
4. vol_window_days=90, n_legs=3, rebalance=168h
gross_frac fixed 0.40 (mirror BAB; dollar-neutral → dd-safe for Gate D).

**Pre-registered OOS:** bridge walk-forward over full window 2023-11-01 → 2026-03-15
(end ≥ 90d before today 2026-06-17). Frozen. Report bridge oos_sharpe verbatim.

**Kill conditions:** bridge trades==0, or oos_sharpe net < 0.3, or non-reproducible
across 3 fresh processes → NO SUBMIT.
