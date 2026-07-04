# Pre-registration — AVAX vol-targeted Donchian breakout (2026-06-23)

CLAIM: AVAX-PERP shows multi-week directional persistence capturable by a
stop-and-reverse Donchian channel breakout (enter long on N-hour high break,
flip short on N-hour low break), sized by inverse realized vol to constant risk.

MECHANISM: AVAX (Avalanche L1) multi-week level is paced by L1-specific
directional catalysts — subnet/Avalanche9000 launches, validator/staking
changes, scheduled AVAX token-unlock vesting cliffs, and capital rotation
across L1s (SOL/AVAX/SUI). Marginal level-mover = narrative/governance
directional flow, not basis/funding-arb. Limit-to-arbitrage: large AVAX float
locked in staking + vesting contracts => thin/costly borrowable spot float and
wide short funding, so a desk that would fade the move cannot size cheaply.
Directional move underreacts and persists ~1-2 weeks before absorption.

WHY PERSISTS: capacity / limits-to-arbitrage (locked+staked float, costly
borrow, wide short funding) — distinct from informational efficiency.

DISTINCT FROM TSMOM crowd: Donchian uses PRICE-CHANNEL breaks (path-dependent
entry/exit levels), not return-sign over a fixed lookback. Different state
machine, different turnover profile.

PRE-REGISTERED VARIANTS (cap 6, will NOT exceed):
  channel lookback in {168h, 240h, 336h} x target_daily_vol in {0.009, 0.012}
  = 6 variants. Exit = opposite-channel break (stop-and-reverse, always deployed).
  rebalance gate 8h (re-size to vol target). max_frac 1.0.

PRE-REGISTERED OOS WINDOW (frozen): start 2023-11-01, end 2026-03-23
  (= today 2026-06-23 minus ~90d). Full-window bridge rf-adj Sharpe is the stat,
  plus both-halves check. No sliding after seeing IS.

related_signals_tried to report: 6 (honest).
