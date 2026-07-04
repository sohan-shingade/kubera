# Session escalation — alice 2026-06-13 — NO SUBMISSION

**Theme attempted:** vol-scaled time-series momentum (managed-futures premium),
fresh market = BTC (not in last-3 SOL/XRP/ETH). Pre-reg:
`alice_2026-06-13_btcvstsmom_prereg.md`.

**Bridge results (2023-11-01 → 2026-03-15, 5bp fees, net oos_sharpe):**

| Variant | OOS Sharpe | Trades | Turnover |
|---|---|---|---|
| BTC single L336/V168 (primary) | **0.06** | 226 | 258x |
| Majors basket BTC+ETH+SOL L336/V168 | **0.20** | 338 | 104x |
| Majors basket L336/V336 | 0.20 | 338 | 104x |
| Majors basket L168/V168 | −0.31 | 430 | 133x |
| Majors basket L504/V336 | −0.58 | 299 | 142x |

5 of 6 pre-registered variants spent. Best honest result **0.20 < 0.3 kill line**.
Basket reproduces bit-identical across 3 fresh procs (low turnover, grid-snapped).

**Why no submission:**
- BTC trend is dead (0.06) — corroborates the standing book (BTC continuous
  directional dead, fee-drag; BTC fresh-edge space mined out).
- The majors basket's only positive legs are ETH and SOL vol-scaled trend, which
  are **already booked** (ethvstrnd336, soltsmom0531) AND both markets are in the
  last-3. A 2-leg ETH+SOL basket would be a mechanism-dup + market-repeat →
  correlation_too_high. The BTC leg that makes it rotation-legal is the one that
  kills the Sharpe.
- Submitting 0.20 would knowingly fail QSD (<0.5 accept bar) and burn a signal_id.
  Step-4 gate (<0.3 → DON'T SUBMIT) applies.

**Escalation (what would unblock fresh alpha):**
1. New data axes — all empty/churned: liquidations, open_interest, orderbook,
   spot (for basis), cross-venue funding (OKX churned to ~3d). Any one of these
   opens a genuinely unmined theme. OI table reportedly "stirring" (few rows) —
   prioritize seeding OI + liquidations.
2. Rotation unblock — the live single-name edges (ETH/SOL trend, BTC funding-fade,
   semivar-long, calendar cells) are booked; rotation forces mined-out surfaces.
3. New markets alone won't help directional themes (alt directional all dead);
   they only pay cross-sectionally, and alt xsect is closed (only BAB/PCA-resid/
   resmom survived, all booked).

Matches the other 06-13 sessions: firm is mined out on cached-data themes.
