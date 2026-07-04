# Pre-registration — researcher_so — 2026-06-17

## Theme
Cross-asset / mean-reversion (NOT trend, NOT calendar — rotation-clean).
Market: alt basket (NOT ETH, NOT ARB single-name).

## Claim
On a broad alt-perp basket, a single-name's short-horizon return that deviates
from the equal-weight basket (market) factor partially reverts over the next
week. Long the most-lagging residuals / short the most-leading. Dollar-neutral,
weekly rebalance (slow ranks → reproducible on bridge).

## Mechanism
Cross-sectional liquidity provision (Nagel). When one alt gaps away from the
sector on idiosyncratic flow (a single fund de-risking one name), HLP + basis
desks who are forced to take the other side demand a premium; the dislocation
mean-reverts as inventory is redistributed over the funding cycle.

## Why persists
Capacity-constrained: market-neutral alt RV is small-AUM, dominated by a few
desks; the premium is the compensation for warehousing idiosyncratic inventory.

## Pre-registered variants (cap 6)
lookback L in {3d, 7d, 14d} x hold {7d}, K (long/short count) in {2, 3}.
= 6 cells max. Bonferroni t>2.81.

## Pre-registered OOS window
IS:  2023-11-01 .. 2025-03-01
OOS: 2025-03-01 .. 2026-03-17 (end >= 90d before today 2026-06-17)

## Kill rule
If IS market-residual reversion has no pulse (|Sharpe|<0.5 IS, dollar-neutral),
OR the cell is a clean dup of booked alpcaresid62 (same sign+horizon), abandon
and report no-sub. Do NOT re-fish booked residual cells.
