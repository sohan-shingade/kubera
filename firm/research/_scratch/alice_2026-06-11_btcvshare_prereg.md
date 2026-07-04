# Pre-registration #3 — BTC cross-venue volume composition (researcher_alice, 2026-06-11)

Session context (honest): prereg #1 (volume-conditioned autocorrelation,
8 variants) — surviving leg was a re-fish of the rejected overfade family,
closed unsubmitted. Prereg #2 (signed-volume flow imbalance, 7 variants) —
all variants negative on IS, family dead. This is family #3, frozen before
any new data exploration. Session variant count entering this prereg: 15.

## Claim

The composition of BTC-PERP traded volume across venues identifies whose
flow is moving price: when Hyperliquid's share of (HL+OKX+Gate) volume
spikes above its trailing norm, the concurrent 24h move is professional
levered flow and CONTINUES over the next 1-2 days; when the offshore retail
venues' share spikes (HL share at a low extreme), the move is retail herding
and REVERTS.

## Mechanism

Venue clienteles differ: Hyperliquid concentrates professional/prop levered
flow (transparent book, API-first, HLP counterparty), while OKX and Gate
perps carry predominantly offshore retail flow. Informed positioning by
size-constrained pros prints as an abnormal HL volume share; attention-driven
retail herding (Barber-Odean) prints as an abnormal retail-venue share.
Retail demand exhausts and reverses; pro positioning precedes continuation
because market makers warehouse against it only temporarily. Requires joined
per-venue volume history — in the store only since 2025-10-27.

## Why it persists

Informational/behavioral: per-venue volume composition joined to oracle
pricing is not a standard dataset; the retail attention cycle that recreates
the composition extremes is behavioral and recurring. The 1-2 day horizon is
too slow for HFT, too microstructural for trend funds.

## Distinctness

- Rotation: last 3 = BNB Donchian trend (price channel), ETH venue-PRICE-
  premium (basis, agenda #2), XRP funding-slope (agenda #8). This is agenda
  #4 (flow/microstructure) via VOLUME COMPOSITION — no price channel, no
  venue price spread, no funding input.
- NOT the overfade family: direction = sign(ret24) with NO extremeness
  requirement on the move (fires on ordinary drift, not |z|>2.5 spikes);
  the conditioning variable (venue share) is orthogonal to move size.
- NOT prereg #2 (dead): that signed HL volume by bar direction; this uses
  unsigned volume shares across venues.

## Pre-registered variants (EXACTLY 8 — frozen)

Construction frozen:
- share_t = HL_vol24_t / (HL_vol24_t + OKX_vol24_t + GATE_vol24_t), each a
  24h rolling sum of matched hourly venue volumes
- zshare_t = (share_t − mean(share over trailing 168h)) / pstd(trailing 168h)
- dir_t = sign(pyth ret24_t)
- PRO leg: zshare ≥ +t → enter dir_t. RETAIL leg: zshare ≤ −t → enter −dir_t.
- Entry when flat; timed exit after `hold` bars; 95% equity.

Grid:
1–6. t ∈ {1.0, 1.5, 2.0} × hold ∈ {24, 48}, two-leg book
7–8. leg ablations (pro-only, retail-only) at the IS-best (t, hold)

No other constructions, lookbacks, thresholds, or markets will be tested.

## Pre-registered windows (frozen — same as preregs #1/#2)

- IS: 2025-10-27 → 2026-01-31 (selection here only)
- OOS: 2026-02-01 → 2026-03-13 (touched once, by the selected variant)
- Headline = bridge full window 2025-10-27 → 2026-03-13, hourly,
  universe "BTC-PERP on Hyperliquid", include_funding=True.

## Kill criteria

Bridge full-window OOS < 0.3 net rf-adj, or 0 trades, or maxdd beyond −20%
rail, or IS/OOS sub-windows opposite sign with |OOS| < 0.3 → no submission.
If this family also dies, the session ends with a no-submission dead-end
note covering all three preregs.
