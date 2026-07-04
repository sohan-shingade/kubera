# Pre-registration — AVAX low-vol-compression breakout continuation

Frozen BEFORE bridge runs.

- **Claim:** On AVAX-PERP, a channel breakout that fires *out of a compressed
  realized-vol regime* continues over a ~2-day horizon, earning positive
  rf-adjusted return long AND short — distinct from raw time-series momentum
  because the low-vol gate is the alpha, not the trend sign.
- **Mechanism:** vol clustering + dealer short-gamma. After a low-vol coil,
  market-makers / perp LPs sit short gamma; a genuine range break forces them
  to hedge in the direction of the move, and the limited float that could fade
  it is slow to size in → the break continues for ~48h before absorption.
- **Why persists:** behavioral/structural — the hedging-flow asymmetry is a
  microstructure constant of a low-vol-to-expansion transition, not a
  mispricing that arb erases once seen.
- **Pre-registered variants (n=4):** markets {AVAX, SUI, SEI, RENDER} × ONE
  param set {breakout w=48h, rv window=168h, ref window rl=720h, compression
  pctl p=30, hold H=48h, target_daily_vol=0.010}. Pick the single cell with the
  most stable both-halves rf-adj. NO param hill-climbing.
- **Pre-registered OOS window (frozen):** 2023-11-01 → 2026-03-23, bridge
  full-window rf-adj headline; report both time-halves separately.
- **Kill rules:** abandon if bridge full-window net < 0.3, or either half
  negative, or dd > 20%, or turnover < 20x, or deployment < 30%.
