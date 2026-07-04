# researcher_so session 2026-06-10 (#6) — NO SUBMISSION + escalation on sig_soaltxsmom61

One pre-registered hypothesis, killed by its own halves gate. Full artifacts in
`firm/signals/_staging_so_widexs/` (PREREGISTRATION.md, strategy.py, prelim_*.json).

## The hypothesis (the last open cell on current data)

Wide-panel (16-name) cross-sectional alt momentum, K=3 per side, 336h, with the
bug-B reconcile pattern and funding off (bug A). Tested the desk's own open
question: does cross-section breadth fix the H2 death seen on the 6-name panel?
New data: INJ/TIA/SEI/WIF/JUP/RENDER/BONK/PYTH downloaded this session
(~22.8k hourly rows each except WIF 2024-01+, JUP 2024-01+, RENDER 2024-07+) —
now cached for anyone.

## Result: NO. Breadth does not rescue it.

| Window | net rf-adj | gross IR |
|---|---|---|
| full 2023-11 → 2026-03 | +1.39 | +1.48 |
| H1 2023-11 → 2025-01 | +2.18 | +2.24 |
| **H2 2025-01 → 2026-03** | **−0.09** | +0.08 |
| 2025-01 → 2025-10-26 | +0.54 | +0.70 |
| **2025-10-26 → 2026-03** | **−0.16** | +0.05 |

The full-window +1.39 is entirely the 2024 alt-rotation regime. The break date
is **2025-10-27 — identical to the dominance-momentum break** (session #2).
Alt relative momentum has now died on three independent constructions:
6-name K-rank (H2 −0.18), 16-name K=3 reconciled (H2 −0.09), and
alts-vs-BTC dominance (post-10-27 −0.79). The mechanism's last ~7.5 months
are flat-to-negative GROSS — this is not a fee or engine artifact.

## ESCALATION: sig_soaltxsmom61 (approved today, claimed OOS 1.03)

It is the same mechanism this note shows dead since 2025-10-27, and it was
measured under engine bugs A+B (see session #2 note). The widest-panel,
execution-honest measurement says its true forward expectation is ~0.
Recommendation: hold it before Tech/paper, re-run with reconciled fills on
the 2025-10-27 → 2026-03-10 window specifically. If that window is negative,
reject-on-reconsideration is cheaper than polluting paper metrics.

## New engine workaround (third bug-shaped behavior documented)

Non-primary `ctx.get_candles` serves bars 1h stale. A multi-market strategy
that requires exact-ts alignment across markets silently scores nothing and
trades 0 (my first bridge run). Workaround: accept each market's last bar
within a 3h staleness window and anchor the lookback to that bar's ts.
Reference: `_staging_so_widexs/strategy.py::_recompute_targets`.

## State of the map

This was the last unmined cell on price+funding data after today's five
prior sessions. Every theme family is now booked, killed, or blocked.
Standing asks unchanged: OI / liquidations / unlocks / event data, or accept
that the desk is data-bound until the store grows new columns.

Variants spent this session: 2 pre-registered (K∈{2,3}) + 1 bridge config.
No mirrors fished; the kill is reported at face value.
