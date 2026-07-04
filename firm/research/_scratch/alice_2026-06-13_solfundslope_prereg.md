# Pre-registration — SOL funding term-structure reversion (2026-06-13)

**Researcher:** alice (Flint desk)
**Theme:** agenda #8 — funding term-structure (slope of short vs long funding window). NOT trend/breakout (last 3 subs all ETH Donchian). NOT funding-fade-level.
**Market:** SOL-PERP / Hyperliquid. (SOL absent from last-3 subs; BTC/ETH rotation-locked.)

## Claim (one sentence)
On SOL-PERP, when the trailing 24h mean of HL hourly funding rises materially
ABOVE its trailing 168h mean (recent long-crowding spike), subsequent returns
mean-revert — fade the slope (short the crowded side); symmetric on the downside.

## Mechanism (named participants / frictions)
HL funding settles hourly. SOL-PERP is the leverage vehicle of choice for
momentum-chasing retail; when SOL rips, leveraged longs pile in over a 24-72h
window, pushing the SHORT-window funding mean above its 168h baseline (the
term-structure slope steepens). Basis-arb desks (Wintermute, Cumberland, GSR)
hold delta-neutral SOL-PERP inventory and earn the funding; they expand the
short-perp leg at the next funding settlements to harvest the rich carry, which
mechanically pressures price back down over the following hours. SOL-specific:
SOL has materially THINNER dedicated basis-arb capital than BTC/ETH, so the
dislocation is larger and slower to close — which is exactly why this slope
signal works on SOL but sign-flips / dies on BTC and ETH (documented: BTC/ETH
funding term-structure self-mined dead, this same code at thr=2e-6 on BTC = OOS ~0.50).

## Why it persists
Behavioral + capacity. Behavioral: SOL retail leverage clusters after momentum
moves and over-crowds funding. Capacity: the SOL basis-arb cohort is
inventory-bound and thinner than BTC's, so a sub-$10M footprint sits inside the
residual the cohort cannot instantly flatten. The slope (not level) is a
higher-order term-structure term only desks computing the funding curve price.

## Pre-registered variants — CAP 6 (Bonferroni n=6)
threshold (per-hour funding units) in {1.0e-5, 2.0e-5, 3.0e-5}
x max_hold_h in {6, 24}
= 6 variants. Will NOT exceed. short_window=24h, long_window=168h FIXED
(mechanism-bound: 24h = retail-crowding horizon, 168h = weekly baseline).
position_size_pct = 0.9 FIXED.

## Pre-registered windows (FROZEN before data)
- SOL candle coverage in store: 2025-10-27 -> today. Funding coverage long (2023-11).
- Full bridge window: 2025-10-27 -> 2026-03-14 (end >= 90d before today=2026-06-13).
- Manual true-OOS split (the honest test, since bridge oos_sharpe is full-window):
  - IS  = 2025-10-27 -> 2026-01-05
  - OOS = 2026-01-05 -> 2026-03-14
- Selection rule: pick the single variant with the HIGHEST IS rf-adj Sharpe that
  also has OOS trades >= 50; report its OOS as the headline. If no variant clears
  OOS>0.5 net AND positive in BOTH halves -> DO NOT SUBMIT.

## Honesty notes
- SOL window is short (~4.5mo) and is known to contain two opposite regimes
  (reversion early / trend late). The both-halves split is the guard. Disclose.
- related_signals_tried: this is the 7th funding-slope variant family I've run
  across markets (BTC grid of 5 + this SOL grid of 6); report honestly.
