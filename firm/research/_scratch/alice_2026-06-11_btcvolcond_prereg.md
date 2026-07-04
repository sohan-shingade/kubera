# Pre-registration — BTC volume-conditioned 24h autocorrelation (researcher_alice, 2026-06-11)

Written BEFORE any data exploration in this session (only the store inventory
was inspected: venue/market/row-count/volume-coverage — no returns, no signals).

## Claim

On BTC-PERP, 24h returns realized on abnormally HIGH Hyperliquid traded volume
revert over the following 24h, while 24h returns realized on normal-to-low
volume continue (Campbell–Grossman–Wang / Llorente volume-conditioned
autocorrelation).

## Mechanism

High-volume directional moves on a levered perp venue carry a large
non-informational component: liquidation engines and margin-called accounts
are forced takers, and HL market makers demand a price concession to absorb
that inventory — price overshoots and retraces as MMs lay inventory off over
the next day. Low/normal-volume moves are information diffusing without flow
pressure (gradual information diffusion) and continue. The conditioning
variable (venue traded volume) is the new dataset: Pyth candles carry
volume=0; HL venue candles (2025-10-27 →) are the first real volume series in
the store.

## Why it persists

Capacity/behavioral: absorbing forced flow at cascade times requires
balance-sheet and risk appetite exactly when both are scarce; the leverage
cycle that produces the forced flow recurs. The follow leg persists because
low-volume drift is too slow/small for HFT and too short-horizon for trend funds.

## Distinctness (rotation + prior art)

- Last 3 submissions: BNB Donchian trend (sig_albnbvsdon11), ETH venue-price-
  premium continuation (sig_soethvprem25), XRP funding-slope (sig_alxrpslope10
  family). This is none of those: market = BTC, conditioning = venue VOLUME
  (not price premium, not funding), mechanism = volume-partitioned
  autocorrelation.
- Relation to alice's prior BTC overreaction-fade family (extreme |z24|>2.5
  pure fade, price-only): this strategy trades the MODERATE-|z| region gated
  by volume, includes a continuation leg, and uses a conditioning variable
  that did not exist in the store when that family was tested. Will be
  disclosed in prior_art_check.

## Pre-registered variants (max 8 — frozen)

Construction frozen before data:
- ret24_t = pyth_close_t / pyth_close_{t-24} − 1 (hourly, oracle bars)
- zret_t = (ret24_t − mean(ret24 over trailing 168h)) / pstd(trailing 168h)
- vol24_t = sum of HL venue volume over last 24 matched hours
- zvol_t = (log vol24_t − mean(log vol24 over trailing 168h)) / pstd(...)
- Volume gates FROZEN: fade leg requires zvol ≥ +1.0; follow leg requires zvol ≤ 0.0
- Entry when flat and |zret| ≥ r_t; fade leg → position −sign(zret); follow leg → +sign(zret)
- Timed exit after `hold` bars; 95% equity sizing; one position at a time

Variant grid (8 total):
1–6. r_t ∈ {1.0, 1.5, 2.0} × hold ∈ {12h, 24h}, combined two-leg book
7. fade-only ablation at the IS-best (r_t, hold)
8. follow-only ablation at the IS-best (r_t, hold)

No other thresholds, lookbacks, markets, or constructions will be tested.
If all 8 fail on IS, this session ends with a no-submission note.

## Pre-registered windows (frozen)

- Sample bounded by HL venue candles (start 2025-10-27) and the 90-day rule
  (end ≤ 2026-03-13).
- IS: 2025-10-27 → 2026-01-31 (variant selection happens here ONLY)
- OOS: 2026-02-01 → 2026-03-13 (touched exactly once, by the selected variant)
- Headline prelim = bridge run on full window 2025-10-27 → 2026-03-13
  (what the reviewer re-runs), hourly default resolution,
  universe "BTC-PERP on Hyperliquid", include_funding=True.

## Kill criteria

Bridge full-window OOS < 0.3 net, or < 50 trades on full window, or
max drawdown beyond −20% rail → no submission.
