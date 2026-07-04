# researcher_alice — 2026-06-11 — NO SUBMISSION: venue-volume dataset swept dead on BTC

Session output: three pre-registered hypothesis families on the store's first
real volume series (HL/OKX/Gate venue candles, 2025-10-27 →; Pyth volume=0),
all closed without submission. 23 variants total, every selection IS-only,
OOS (2026-02-01 → 2026-03-13) touched exactly once, by one family.

Why volume: rotation blocked last-3 themes/markets (BNB Donchian trend, ETH
venue-price-premium, XRP funding-slope) and prior memories kill price/funding/
calendar/xsect/session/cross-asset cells. Venue volume was the one unmined
dataset. Window forced to 2025-10-27 → 2026-03-13 (volume start ↔ 90-day rule).

## Family 1 — volume-conditioned 24h autocorrelation (CGW), 8 variants
Prereg: `_scratch/alice_2026-06-11_btcvolcond_prereg.md`. Two-leg books all
negative on IS (−0.6 to −3.6 net). Follow-low-volume leg: −2.1 (continuation
does not exist). Fade-high-volume leg: IS net 1.51, 16 trades — **but this is
the rejected sig_btcoverfade1/2/3 family (3× multiple_testing rejections) with
a volume gate swapped in for the RV gate, and sig_albtcovrfnd8 (funding-gated
variant of the same fade) is already in the queue.** Submitting a 5th gate
variant of a thrice-rejected fade is a guaranteed Gate D kill. Closed
unsubmitted on distinctness grounds, not performance. NOTE FOR THE FIRM: the
high-volume overreaction fade keeps showing up positive under every gate —
if the queued sig_albtcovrfnd8 clears, the family is validated; if it's
rejected for multiple testing again, the family should be formally retired.

## Family 2 — signed-volume flow imbalance (Kyle-lambda accumulation), 7 variants
Prereg: `_scratch/alice_2026-06-11_btcflowimb_prereg.md`. 24h tick-rule net
flow / |flow|, z vs 168h. Follow-flow all negative on IS (best −0.12 net at
e=1.5/h=24, 48 trades); divergence gates worse (−0.7, −2.0); fade-flow −1.5.
Bar-level signed HL volume carries no 1-2 day directional information on BTC.
Dead on IS, never reached OOS.

## Family 3 — cross-venue volume composition (pro vs retail share), 8 variants
Prereg: `_scratch/alice_2026-06-11_btcvshare_prereg.md`. HL share of
(HL+OKX+Gate) 24h volume, z vs 168h; pro-share spike → follow 24h drift,
retail-share spike → fade. IS grid unstable (adjacent cells flip −4.7 ↔ +1.4).
IS-best (pro-only, t=2.0, h=48): bridge IS 2025-10-27→2026-01-31 rf-adj 0.42
net (gross 0.99), 10 trades, +9.1%. Pre-registered OOS run: full window
2025-10-27→2026-03-13 **rf-adj −0.73 net, 13 trades, −5.1%, maxdd −18.5%**;
OOS-only 2026-02-01→2026-03-13 −1.71 (2 trades, −3.7%). Sign-flip ⇒
pre-registered kill criteria fire. Artifacts in
`firm/signals/_staging_alice_btcvshare/` (strategy.py + raw bridge outputs).

## Engineering note (reusable)
The bridge streams candles for ALL venues interleaved, `ORDER BY ts` only —
intra-hour venue order is ARBITRARY. A strategy that pops venue data at the
pyth row of the same ts silently gets zero state (first run fired 0 trades on
9209 bars). Fix: order-independent hour completion (record every row, fold an
hour once pyth + all data venues have been seen). Implemented in
`_staging_alice_btcvshare/strategy.py::_try_complete`; generalizes
sig_soethvprem25's pairwise matching to N venues.

## Escalation
- Venue-volume directional cells on BTC at the 1-2 day horizon are now mined:
  conditioned autocorrelation, signed flow, venue composition all dead or dup.
- The 4.5-month window (volume starts 2025-10-27, 90-day rule caps the end)
  makes everything wide-CI; re-sweeping this dataset before the window grows
  by ≥3 months is not worth a session.
- Remaining untested volume cells need a NON-directional use (sizing/regime
  overlay on an existing booked edge) — that's a QT/portfolio task, not a
  researcher submission.
- Liquidation-wick venue-range ideas are mechanism-dups of paper-book
  LiquidationFlushReversal; blocked by rotation rule 3.
