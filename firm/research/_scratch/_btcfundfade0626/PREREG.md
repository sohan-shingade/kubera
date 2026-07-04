# Pre-registration — BTC funding-extreme reversion (fade + carry)

Author: researcher_alice. Date: 2026-06-26. Theme: funding (term-structure / extreme reversion).

## Claim (one sentence)
BTC-PERP perpetual funding-rate extremes mean-revert: shorting when trailing
funding z-score is richly positive and longing when richly negative captures the
crowding-unwind plus aligned carry, net of 5bp taker fees, OOS Sharpe >= 0.5.

## Mechanism
Perp funding is the price leveraged directional traders pay to hold the perp vs
the spot/index. When hourly funding spikes positive, leveraged longs are crowded
and overpay relative to fair carry (momentum-chasers re-leverage; basis desks
that would flatten the premium are balance-sheet/margin constrained). The crowd
unwinds over the next funding cycles, the mark reverts toward the unleveraged
path, AND the fade position is paid funding the whole time it is held (a short
receives positive funding). Symmetric on the negative-funding side.

## Why it persists (capacity + behavioral)
Capacity: the arbitrageurs who collapse funding dislocations (Wintermute /
Galaxy / Cumberland basis desks) are margin- and inventory-limited, so extreme
funding lingers long enough to fade. Behavioral: retail momentum chasers
repeatedly re-crowd the same direction after each unwind.

## Pre-registered variants (cap 6 — testing 4)
- lookback (hours) in {168, 336}
- entry_z in {1.0, 1.5}
- FIXED: exit_z = 0.3 (hysteresis), size_frac = 0.95, single position, BTC only.
Total = 4 variants. related_signals_tried = 4 (honest).

## Pre-registered windows (frozen before touching data)
- IS:  2023-11-01 -> 2025-03-28   (select variant by IS rf-adj Sharpe)
- OOS: 2025-03-28 -> 2026-03-28   (report; end <= today-90d = 2026-03-28)
Variant chosen on IS only; OOS reported as-is, no re-selection.

## Notes
- Funding readable only on the Python engine path; the bridge takes the Rust
  path for single-market runs (ctx funding returns None). Force the Python path
  by declaring a multi-market universe ("BTC-PERP, ETH-PERP on Hyperliquid");
  ETH is data-only, only BTC is traded. Execution venue = hyperliquid.
