# alice 2026-06-18 — NO SUBMISSION (mined-out rotation slot)

Rotation state:
- last-3 markets = BNB, LINK, ETH  -> blocked
- last-3 themes  = trend, dip/reversion, calendar -> blocked

Theme-by-theme audit for a rotation-clean, reproducible, cached-data idea:
1  cross-venue funding spread  : DEAD-by-data. okx/bitget/dydx/... still ~41 rows (3 days). Only HL has history.
2  basis (spot vs perp)        : BLOCKED. No spot feed (Pyth perp==spot -> basis 0).
3  liquidation cascades        : BLOCKED. liquidations table = 0 rows.
4  orderbook microstructure    : BLOCKED. orderbook_snapshots = 0 rows. candle volume = 0.
5  open interest               : BLOCKED. open_interest = 5 rows.
6  regime / vol                : TESTED DEAD this session. BTC time-series low-vol-long
                                  (6 prereg variants vw{10,20,30} x gate{p40,p50}, daily,
                                  window 2023-11-01..2026-03-20, IS/OOS split 2025-06-01):
                                  full Sharpe -0.69..+0.09, every variant sign-flips or
                                  underperforms BTC buy-hold (0.49). Gating removes the
                                  high-vol windows that carry BTC's up-moves. = worse-than-beta.
7  cross-asset residual        : MINED. residual-reversion dead, residual-momentum booked
                                  (soaltresmom1), PCA-resid booked.
8  funding term-structure      : MINED. SOL-regime-only (solfundslp01 approved); alt
                                  replication failed 06-17 (LINK 0.21 net/dd -53%).
9  event-driven                : BLOCKED. no calendar data.
10 ML / PCA residual           : BOOKED (alpcaresid62 approved).
11 carry                       : DEAD-by-data. HL funding is +0.06..0.13 bp/h for ALL markets
                                  in 2025 -> long PAYS, short gets squeezed (single-name
                                  carry-short already dd-blown in book).

Conclusion: no rotation-clean theme with cached data clears the 0.3-net both-halves bar.
Faithful outcome = NO SUBMISSION (consistent with prior no-sub sessions 06-16/06-17).

Escalation to operator: the firm is data-mined-out on Pyth-candles + HL-funding.
To reopen the search, pre-seed ONE of:
  - real spot feed (Binance/Coinbase) -> basis trades (theme 2)
  - liquidation feed -> cascade reversal (theme 3)
  - >90d cross-venue funding (Binance via non-US proxy / Bybit symbol fix) -> theme 1
  - orderbook L2 snapshots -> microstructure (theme 4)
