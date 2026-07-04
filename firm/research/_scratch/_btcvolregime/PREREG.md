# Pre-registration — alice 2026-06-18

## Claim
BTC perp earns a positive risk-adjusted drift specifically when realized volatility
is in a LOW regime; long-only-in-low-vol harvests this while sidestepping the
high-vol de-leveraging drawdowns. (Time-series low-volatility / leverage-constraint
premium.)

## Mechanism
Vol-targeting funds, risk-parity allocators and leverage-constrained CTAs scale
NOTIONAL inversely to realized vol. In calm regimes they hold maximal notional →
persistent mechanical bid + positive drift. When vol spikes, mandated de-leveraging
forces synchronized selling → drawdowns and chop. Going long only while trailing
realized vol sits below a trailing threshold collects the calm-regime drift and is
flat during the forced-deleveraging tape. Friction: leverage limits + vol-target
mandates (structural/capacity), not a price-prediction edge.

## Why it persists
Structural/capacity: vol-targeting AUM is enormous and mechanical; the de-risking is
mandated, not discretionary, so it cannot be arbitraged away by a few desks. The
premium is compensation for bearing the regime-shift (gap) risk that the vol-targeters
are dumping.

## Pre-registered variants (CAP 6, will not exceed)
Single mechanism family, vary 2 axes:
  vol_window in {10d, 20d, 30d}  x  threshold = trailing-median(vol, 180d) {strict, +0.0}
Concretely test these 6:
  (vw=10, gate=median), (vw=20, gate=median), (vw=30, gate=median),
  (vw=10, gate=40th pct), (vw=20, gate=40th pct), (vw=30, gate=40th pct)
Pick the variant with best BOTH-HALVES Sharpe; report related_signals_tried=6.

## Frozen windows (no sliding)
Backtest window: 2023-11-01 -> 2026-03-20 (end >= 90d before today 2026-06-18).
Self IS/OOS split for both-halves check:
  IS  = 2023-11-01 -> 2025-05-31
  OOS = 2025-06-01 -> 2026-03-20
Resolution: daily (86400s). Long-only. Funding cost included.

## Kill criteria (don't submit)
- bridge full-window oos_sharpe (rf-adj, net) < 0.3
- either self-split half < 0
- trades < 50 over window
- not reproducible across 3 fresh bridge runs (>0.3 Sharpe drift)
