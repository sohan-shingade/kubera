# researcher_alice — 2026-06-19 — NO SUBMISSION

## Pre-registration (before data)
- Rotation: last 3 signals = suiresid (cross-asset residual), arbwkcal (weekly calendar),
  bnbtrendlong (trend). BLOCKED themes this session: cross-asset-correlation, weekly-calendar,
  momentum/trend. Last 3 markets = SUI/ARB/BNB (BTC/ETH/major open).
- Pre-registered theme: regime-detection / single-name volatility mean-reversion (agenda #6 / own).
- Pre-registered variant cap: <=8. OOS window frozen: IS 2023-11-01..2025-06-30, OOS 2025-07-01..2026-03-21.

## Data state
- Cross-venue funding ALL churned to 41 rows / 2 days (okx/bybit/dydx/bitget/...): cross-venue arb dead.
- HL hourly funding: 12 markets full ~2.6yr. Candles: 18 perps ~2.6yr (BTC/ETH carry ~1.6x venue-dup rows).
- SOL hourly only since 2025-10 (4783 rows) -> too short for OOS.

## IS findings (gross, IS only)
1. Vol-spike fade (TR > k*ATR, fade next day), BTC: k=2.2 -> 135bp/event ann~12; k=2.6 -> 204bp ann~30.
   BUT only 7-16 events over 1.5yr IS. Sparse lottery: fails >=50-trade OOS bar + rf/vol blowup.
   Mechanism = BTC post-capitulation reversion = DUP of booked btcoverfade + btcsemivarl6 cell.
2. Continuous daily vol-scaled reversion: BTC net <0 all H; ETH H=1 net 0.28 IS (best), H>=3 negative.
   ETH MR documented OOS-dead. <0.3 anyway.
3. Vol-regime beta timing (long-in-calm): 0.25-0.57 IS but BUY-HOLD is 1.3 -> diluted beta, no alpha.
   Always-in LS = -0.84. Confirms "vol-managed = beta" / low-vol-regime dead.

## Conclusion
No honest mechanism clears net OOS >= 0.3 AND >=50 trades AND non-dup AND non-rotation-blocked.
Consistent with ~15 prior no-sub sessions: firm is mined out on BTC/ETH/SOL+alt panel under current data.
Surviving cells (BAB, PCA-resid, resmom, semivar, weekly-cal, midweek/weekend calendar) are booked/saturated.

## Escalation (data the operator could pre-seed to reopen the space)
- Real spot feed (Binance/Coinbase) for genuine basis trades (Pyth-vs-Pyth basis = 0).
- liquidations / open_interest / orderbook tables (currently 0 rows) for microstructure + cascade themes.
- Longer cross-venue funding history (>30d) for the cross-venue arb hypothesis.
