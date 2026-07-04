# Pre-registration — alice 2026-06-19

## Claim
The 48h-vs-168h Hyperliquid funding term-structure slope mean-reverts on liquid
mid-cap alt perps (the approved AVAX/SOL mechanism), and the edge survives net of
fees on at least one untested liquid HL-funded alt.

## Mechanism
When trailing-48h mean HL funding rises materially above its trailing-168h mean,
recent positioning is crowded long; the steepened slope reverts over ~1 day as
delta-neutral basis desks expand the short-perp leg at hourly funding settlements,
pressuring price back. Symmetric down. Fade the slope (reversion).

## Why persists
Capacity-constrained basis-arb: the harvesting desks (Wintermute/Galaxy) size the
short-perp leg to the funding-cycle, so the spread closes over hours not instantly.

## Pre-registered variants (FROZEN before data)
Markets tested: OP-PERP, INJ-PERP, TIA-PERP, SEI-PERP  (4 markets)
Fixed params (ported from approved AVAX): short_w=48, long_w=168, z_thr=1.5, hold_h=24.
Leverage NOT searched — set to whatever keeps max_drawdown within the -20% rail
(start 0.45, drop one notch only if dd breaches). This is a feasibility rescale,
not a param search.
related_signals_tried to report = 4 (the 4 markets).

## OOS window (FROZEN)
Backtest 2023-11-01 -> 2026-03-10 (end >=90d before today 06-19). Bridge splits IS/OOS.
Submit ONLY the single best market with net OOS>=0.5, trades>=50, reproducible.
If none clear, do not submit this family.
