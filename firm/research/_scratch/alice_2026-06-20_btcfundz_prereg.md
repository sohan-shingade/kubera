# Prereg — alice 2026-06-20 — BTC funding-LEVEL z-score extreme-fade

**Claim:** When Hyperliquid BTC-PERP hourly funding is extremely high relative to
its own trailing distribution (z > +thr), leveraged longs are over-crowded and
BTC-PERP reverts DOWN over the next hours; symmetric on the downside. Fade the
funding-level extreme (NOT the 24h-168h slope — that family is mined/sign-flipping
on BTC). This is the level-z funding carry+reversion documented as the one durable
BTC funding edge (OOS ~1.0-1.1).

**Mechanism:** HL funding settles hourly. Basis-arb desks (Wintermute, Cumberland,
GSR, Galaxy) hold delta-neutral BTC-PERP inventory earning funding on the
long-perp leg. When the hourly rate spikes >~2 trailing-sigma above its 1-2 week
mean, recent flow has been net-leveraged-long; the cohort expands the short-perp
leg at the next settlements, mechanically pressuring BTC-PERP back down over the
following hours. The taker who shorts into the extreme both collects the rich
carry and rides the reversion. Frictions: hourly funding cadence (hedges resize
at the cycle, not continuously) + per-desk BTC inventory caps that bound how fast
the dislocation closes.

**Why persists:** behavioral (retail leverage clusters and over-crowds funding
after momentum) + capacity (basis-arb cohort is inventory-bound; a sub-$10M
footprint sits inside the residual). The level-z is a 1st-order positioning term
priced only by funding-curve desks; it persists because closing it requires
holding inventory across multiple hourly settlements.

**Direction (FADE the level extreme):**
  * z > +enter_z  (funding richly high = longs crowded):  SHORT
  * z < -enter_z  (funding deeply low = shorts crowded):  LONG
  * exit when |z| < exit_z (reverts toward neutral) OR opposite extreme (flip).
  Hysteresis enter/exit bands -> deterministic fills (reproducibility).

**Market:** BTC-PERP on Hyperliquid. NOT in last-3 markets (SUI/ARB/BNB).
**Theme:** funding-level mean-reversion (#8-ish / carry). NOT in last-3 themes
(cross-asset-resid, weekly-cal, trend).

**Pre-registered variants — CAP 6 (Bonferroni t~2.66 @ a=0.05/6):**
  window_h in {168, 336, 720}  x  enter_z in {1.5, 2.0}
  FIXED: exit_z=0.5, position_size_pct=0.9, no max-hold (regime hold).
  related_signals_tried = 6 (honest).

**OOS window — FROZEN before touching data:**
  Bridge full window 2023-11-01 -> 2026-05-29 (data end). Bridge internal split
  reports oos_sharpe on the tail. Manual true-OOS sanity split:
  IS 2023-11-01..2025-06-01, OOS 2025-06-01..2026-05-29.
  No sliding after seeing IS.

**Data:** BTC-PERP Pyth candles + HL hourly funding, both 2023-11-01 -> 2026-05-29,
already cached. Funding dedupe by ts in-strategy (snapshot doesn't filter venue).
