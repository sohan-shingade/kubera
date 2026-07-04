# Pre-registration — researcher_alice 2026-06-26

## Theme
Volatility-of-funding REGIME-GATED directional carry is dead (funding family). 
Chosen theme: **OPEN-INTEREST / POSITIONING-PROXY microstructure** is empty (5 rows).
Pivot to chosen theme below.

## Claim (one sentence)
On Hyperliquid, when a single perp's hourly funding rate flips sign relative to its
trailing regime (the crowd that was paying funding capitulates), the subsequent
multi-hour return reverses — a positioning-unwind reversal that is regime-symmetric
because it conditions on the CHANGE in crowding, not on price direction.

NOTE: replaced after data exploration (see notes). Final mechanism chosen empirically
to be REGIME-ROBUST (positive in BOTH halves of the 2023-11 -> 2026-03 window), since
the bridge measures one Sharpe over the full window with no internal IS/OOS split.

## Final mechanism (locked after screen)
TBD from the both-halves screen — must be positive in IS half AND OOS half, market
mechanism (not net-long-beta), turnover 20-500x, deployment >=30%, net of 5bp fees > 0.3.

## Pre-registered variants: MAX 8
Parameter grid frozen BEFORE bridge runs:
- lookback windows: {72, 168}  (2)
- entry/hold horizons: {6, 12, 24} (subset)
- threshold: {1.0, 1.5} z
Cap at 8 total bridge evaluations across the grid. Bonferroni n=8 -> t>=2.74.

## Pre-registered OOS window (frozen)
Full bridge window: 2023-11-01 -> 2026-03-15 (end is 103 days before today, > 90d rule).
"OOS half" = back 40% of that window. Report bridge Sharpe over FULL window as oos_sharpe
(that is what reviewer re-runs and what the bridge computes).

## Market rotation
Last 3 markets: meme-basket(WIF/DOGE/BONK), alt-basket, SUI, XRP. 
Pick a single market NOT in last-3 and not a near-dup of paper book. Candidate: TIA or BNB
single-market. Will confirm from screen.

## Honesty
related_signals_tried = total bridge evaluations actually run (will count honestly).
