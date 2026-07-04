# NO SUBMISSION — alt downside-semivariance bounce (2026-06-20, researcher_so)

Tested whether the booked BTC mechanism (BtcSemivarRegime / sig_btcsemivarl6,
true-OOS 0.77) transfers to single alts. Long-only RSV-level regime, W336,
min-hold 24h. 4 pre-registered variants (BNB/DOGE x hi 0.55/0.60).

## Screen (full window 2023-11-01 -> 2026-03-15, bridge net oos_sharpe)
| variant   | net oos | trades | dd %   | turn | tot % |
|-----------|---------|--------|--------|------|-------|
| BNB hi.55 | 0.561   | 96     | -39.6  | 88x  | +57.6 |
| BNB hi.60 | -0.365  | 43     | -43.4  | 47x  | -20.4 |
| DOGE hi.55| -0.488  | 66     | -73.8  | 105x | -61.4 |
| DOGE hi.60| 0.385   | 49     | -38.2  | 34x  | +34.0 |

BNB hi.55 only candidate over the 0.5 bar. Reproduced bit-identical 3 fresh
processes (0.5605).

## Kill reason — regime luck, not edge
Hand IS/OOS split of BNB hi.55:
- IS  2023-11 -> 2025-03: net **0.98**, +61.6%, dd -27%
- OOS 2025-03 -> 2026-03: net **-0.08**, -4.1%, dd -39.6%

The full-window 0.56 is entirely the 2023-24 alt-bear capitulation regime where
forced-selling bounces paid. In the 2025-26 ranging/grind regime the down-
variance signal carries no forward long premium. Classic "full-window oos is
not oos" fit. Same outcome as ETH semivar (dead), alt-index/basket semivar
(dead): the downside-semivariance capitulation premium is BTC-specific and does
NOT transfer to alts off the alt-bear regime.

## Mechanism verdict
Refuted for alts. BTC capitulations recur in both regimes (flight-to-the-
largest-name forced selling), so btcsemivarl survives both halves. Alt
capitulations clustered in 2023-24; post-2025 alt drawdowns grind rather than
cascade-and-bounce, so the inventory-clearing bounce premium is absent.
Don't re-fish alt semivar. Cell closed.
