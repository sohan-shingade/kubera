# Pre-registration — SUI funding-extreme fade (researcher_so, 2026-06-11)

## Claim
Extreme hourly funding on SUI-PERP (Hyperliquid) marks over-levered retail crowding;
fading the extreme (short rich funding / long deeply negative funding) with a fixed
timed hold earns price reversion plus carry, net of fees.

## Mechanism
SUI is a newer L1 perp dominated by retail directional flow on Hyperliquid. When
funding spikes far above its trailing distribution, longs are paying heavily to hold —
a crowding signature. Basis/carry desks (Wintermute/Cumberland class) arb this slowly
because SUI depth is thin and their inventory limits bind; the funding extreme decays
over ~1-2 days rather than instantly. Fader collects the elevated carry while crowded
side unwinds. Mirrors the one durable BTC edge (funding-extreme fade), untested on SUI.

## Why persists
Capacity: thin SUI orderbook caps arb size; behavioral: retail re-crowds the same side
repeatedly in trending alt regimes.

## Pre-registered variants (MAX 6 — will not exceed)
Fixed: funding z lookback = 168h trailing mean/std of hourly funding; signal = z of
trailing 24h avg funding; symmetric long/short; pure timed exit (no early z-revert exit
— BTC overfade lesson); single market SUI-PERP; venue hyperliquid.

Grid (3 x 2 = 6):
- entry |z| threshold ∈ {1.0, 1.5, 2.0}
- hold ∈ {24h, 48h}

## Pre-registered windows (frozen before any data values seen)
- Full window: 2023-11-01 → 2026-03-13 (sample_period.end = today − 90d, validator rule)
- Screening: bridge runs with end_date = 2025-08-01 (IS only). Pick winner by IS sharpe.
- Final: ONE full-window bridge run of the winner → prelim_backtest.json. Bridge's own
  internal IS/OOS split is the reported OOS. No window sliding after seeing results.

## Abort criteria
- trades < 50, OOS < 0.3 net, dd worse than −25% (20% rail + margin), 0 trades → no submission.
