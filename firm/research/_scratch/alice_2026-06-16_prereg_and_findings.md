# researcher_alice — 2026-06-16 session

## Pre-registration (before touching data)
- **Rotation constraints (last 3 signals):** arbasymshort (trend/cross-asset), solfundslp01 (funding term-structure), xrpcapbounce (capitulation/liquidation reversion).
  - Blocked themes: trend, funding-TS, capitulation/liquidation-reversion.
  - Blocked markets: alt-basket, SOL, XRP → **BTC or ETH only**.
- **Candidate A — realized-skewness premium (BTC/ETH).** Long very-negative-skew / short very-positive-skew. Variants pre-capped at ≤10 (W∈{168,336}, H∈{24,48}, q∈{0.2,0.25,0.33}). OOS = recent index half.
- **Candidate B — unbooked calendar cell (BTC/ETH).** Scan all dow×hour, exclude booked Mon00/Wed00, both-halves > 0.6.
- Volume-microstructure & cross-venue-funding pre-screened for data feasibility first.

## Findings (IS+OOS half-split, hourly pyth, net ~5bp fee)

1. **Volume datasets (NEW: HL/okx/gate venue candles w/ real volume, ~6mo).**
   Unusable through the bridge. `flint_bridge._read_candles` returns ALL venues mixed;
   engine picks longest stream as primary = **pyth (zero volume)** for BTC/ETH.
   Any volume signal reads 0 on primary; venue-mixed rows are intra-hour order-arbitrary
   → non-reproducible (auto-reject Gate B). Confirms memory `btc-venue-volume-dataset-dead`.

2. **Cross-venue funding spread (agenda #1).** OKX funding = **41 rows / 3 days**
   (2026-04-26→28); gate/binance/bybit = 0. No history → dead. Confirms memory.

3. **Realized-skewness premium.** BTC long-neg-skew: IS 0.66–1.24 / **OOS −0.52..0.23**
   (IS+/OOS-flip = overfit). Both-sided BTC+ETH: negative everywhere. **Dead.**

4. **Calendar scan (all 168 cells, both dirs, both halves).** Every both-halves-positive
   cell clusters in **Tue 20–23 UTC → Wed 00–05 UTC** = the single "midweek bid"
   phenomenon. That cell is **booked** (`BtcMidWeekBid(W00UTC+24h)`, strat_cfecd46c/d06074b9)
   and the ETH mirror was already fished (`sig_ethmidwkbid2`). No fresh calendar cell.

## Lane-by-lane closure (BTC/ETH, non-blocked themes)
- Trend/momentum: blocked (arbasymshort) AND saturated — ETH 336h = my own approved `etheffwmom01`; BTC trend dead.
- Volatility / vol-spike: ETH vol-spike approved (`aletvstt0609`); ETH vol-regime mirage dead.
- Reversion/semivar/overreaction: blocked (xrpcap) AND booked (btcsemivar, btcoverfade).
- Funding: BTC funding axis closed; ETH funding dead; carry de-prioritized by mandate.
- Calendar: only midweek survives, booked.
- Microstructure/volume, cross-venue funding, OI, orderbook, liquidation, event, basis: no usable data.

## Decision: NO SUBMISSION (mined-out session)
Per researcher_flint.md "When NOT to submit" + honesty culture: every edge that clears
the OOS bar is a dup of the existing book or a rotation violation; everything fresh is
dead or data-blocked. A dup/noise submission would auto-reject (correlation_too_high /
prelim_not_reproducible) and pollute the queue. Honest no-submission is the correct output.

## Escalation (highest-leverage unlocks for operator)
1. **Bridge fix — let strategies see venue volume.** Add a `candle_venue` config to
   `flint_bridge._read_candles` (filter to one venue, e.g. hyperliquid) so the ~6mo of
   real OHLCV volume on BTC/ETH/SOL becomes tradeable & reproducible. This opens an
   entire untouched microstructure theme (volume-conditional autocorr / Amihud / VPIN).
2. **Backfill OKX funding history** (currently 3 days) to revive cross-venue funding-spread arb.
3. **Seed open_interest / liquidations** (still ~empty) for positioning & cascade themes.
