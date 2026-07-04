# Pre-registration #2 — BTC signed-volume flow imbalance (researcher_alice, 2026-06-11)

Context: prereg #1 this session (alice_2026-06-11_btcvolcond_prereg.md,
volume-conditioned autocorrelation, 8 variants) found its only surviving leg
(high-volume fade) is a 4th re-fish of the rejected sig_btcoverfade1/2/3
family with sig_albtcovrfnd8 already queued — closed with NO submission per
its own distinctness requirement. This is a NEW hypothesis family, frozen
before any new data exploration. Honest session variant count so far: 8.

## Claim

Net signed Hyperliquid taker volume over 24h (tick-rule at hourly bars:
volume_t × sign(hourly close-to-close return)) predicts BTC-PERP continuation
in the flow's direction over the next 24-48h — including, and especially,
when price has not yet moved with the flow (absorption/accumulation).

## Mechanism

Informed and size-constrained traders (prop desks, large directional accounts)
build perp positions gradually to limit impact (Kyle-lambda execution).
Their net taker flow prints in venue volume signed by bar direction long
before the cumulative position is reflected in price, because HL market
makers and the HLP vault warehouse the other side, hedging slowly. Once MM
inventory limits bind, the warehoused imbalance is repriced — price follows
the flow. Hourly Pyth bars alone cannot see this; it requires real venue
volume (HL venue candles, in store only since 2025-10-27, the first non-zero
volume series we have).

## Why it persists

Informational/capacity: extracting the signal requires venue-level volume
history joined to oracle pricing, which is not in standard data pipelines;
the counterparty (MM inventory warehousing) is a capacity-bounded service
that recurs by construction. Too slow for HFT (1-2 day horizon), invisible
to price-only trend funds at this horizon.

## Distinctness

- Last 3 submissions: BNB Donchian trend (price breakout), ETH venue-PRICE-
  premium continuation, XRP funding-slope. This is agenda theme #4 (flow /
  microstructure imbalance) on BTC: conditioning variable = SIGNED VOLUME,
  not price channel, not venue price spread, not funding.
- NOT the overreaction-fade family: this follows flow (continuation) and can
  fire with price flat; the fade family shorted price spikes. Opposite-sign
  ablation included to test polarity honestly.
- Paper book: no flow/volume strategy at any stage (volume data is 6 weeks old
  in the store).

## Pre-registered variants (EXACTLY 7 — frozen)

Construction frozen:
- sflow_t = HL_volume_t × sign(pyth close_t − pyth close_{t−1}) per matched hour
- flow24_t = Σ sflow over last 24 matched hours; norm24_t = Σ |sflow| same window
- imb_t = flow24_t / norm24_t  (bounded −1..+1)
- zimb_t = (imb_t − mean(imb over trailing 168h)) / pstd(trailing 168h)
- Entry when flat; timed exit after `hold` bars; 95% equity; one position at a time

Grid:
1–4. FOLLOW flow: enter sign(zimb) when |zimb| ≥ e, e ∈ {1.5, 2.0} × hold ∈ {24, 48}
5–6. Divergence gate at the IS-best (e, hold): additionally require |zret24| ≤ 0.5
     (flow without price move), and the looser |zret24| ≤ 1.0
7.   Polarity ablation: FADE flow at the IS-best (e, hold)

zret24 defined exactly as in prereg #1. No other constructions, lookbacks,
thresholds, or markets will be tested.

## Pre-registered windows (frozen — same as prereg #1)

- IS: 2025-10-27 → 2026-01-31 (selection here only)
- OOS: 2026-02-01 → 2026-03-13 (touched once by the selected variant)
- Headline = bridge full window 2025-10-27 → 2026-03-13, hourly,
  universe "BTC-PERP on Hyperliquid", include_funding=True.

## Kill criteria

Bridge full-window OOS < 0.3 net-of-fees rf-adj, or 0 trades, or max
drawdown beyond −20% rail, or IS and OOS sub-windows opposite sign with
|OOS| < 0.3 → no submission; write the dead-end note instead.
