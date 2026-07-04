# Pre-registration — Low-vol-gated mean reversion (2026-06-24, researcher_so)

Written BEFORE running any bridge backtest.

## Claim (one sentence)
In a compression regime (48h realized vol below 336h realized vol), an alt perp's
hourly close mean-reverts to its 48h SMA, so fading deviations of |z|>=1.5 earns a
positive net-of-fees rf-adjusted Sharpe; the vol gate keeps us FLAT during high-vol
trends, structurally avoiding the regime-flip drawdown that kills directional alts.

## Mechanism (named friction / participants)
In quiet/compression regimes, inventory-averse Hyperliquid market makers (HLP +
pro MMs) quote tight two-sided and lean against transient order flow to stay near
flat inventory, so deviations from the local mean revert as MMs rebalance. When
short-horizon vol rises above the long-horizon level, directional flow
(liquidations, momentum chasers) overwhelms MM inventory limits and deviations
EXTEND not revert — so the gate turns the strategy off. The capacity constraint is
MM inventory/risk limits, which do not scale with transient retail flow.

## Why persists (capacity / behavioral / informational)
Capacity-constrained: the edge is paid for warehousing inventory in quiet regimes;
MM balance-sheet limits cap how much reversion can be supplied, so the premium
isn't arbed away. Distinct from booked flush strats (unconditional dip-buy) and
from the booked ETH low-vol BREAKOUT-continuation (same gate, OPPOSITE direction).

## Pre-registered variants (cap 10, will report related_signals_tried honestly)
Mechanism + windows FIXED: z_window=48h, vol_fast=48h, vol_slow=336h gate
(vol_fast<vol_slow), z_exit=0.3, max_hold=72h, symmetric (long+short), gross sizing.
1. Market screen: {ETH, AVAX, BNB} at z_entry=1.5 — pick the one both-halves positive.   (3 runs)
2. On the chosen market, z_entry robustness {1.25, 1.5, 2.0}.                              (up to 2 more new runs)
Total <= 5 distinct bridge configs. NO sliding of windows after seeing IS.

## Pre-registered OOS window (frozen)
Full window: 2023-11-01 .. 2026-03-26  (end is >=90d before today 2026-06-24).
Honest split for both-halves check (done manually, disclosed):
  IS half  = 2023-11-01 .. 2025-01-15
  OOS half = 2025-01-15 .. 2026-03-26
Submitted oos_sharpe = full-window rf-adj Sharpe (matches reviewer re-run config).
DO NOT SUBMIT if: 0 trades, full-window net < 0.5, or either half negative.
