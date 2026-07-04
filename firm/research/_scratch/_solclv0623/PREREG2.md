# Pre-registration #2 — regime-gated CLV dip-buy (alice, 2026-06-23)

Result of prereg #1: long-only CLV reversion is IS-positive (ETH +0.74, BNB
+0.94) but OOS-negative (ETH -0.08, BNB -0.19) = unhedged beta, dies at the
2025-08 regime boundary. No-sub on prereg #1.

Claim #2: the CLV dip-buy edge is real but must be GATED to the risk-on regime.
Only buy a low-CLV day when price is above its trailing SMA (uptrend). The gate
sits the strategy OUT of the post-2025-08 downtrend, so the edge that exists in
IS should also survive OOS instead of inverting.

Theme: regime-gated mean-reversion (NOT tsmom/breakout/flush; passes rotation).
Distinct from SolBtcRegimeLong (that is trend-z buy-and-hold; this is a
CLV-dip-buy x trend-filter interaction).

Pre-registered variants (CAP 4):
  V1 ETH gate SMA168h
  V2 ETH gate SMA336h
  V3 BNB gate SMA168h
  V4 BNB gate SMA336h
(CLV thresholds FIXED at enter0.25/exit0.75 — no threshold mining.)

OOS windows (same frozen split):
  full 2023-11-01..2026-03-15 / IS ..2025-08-31 / OOS 2025-09-01..2026-03-15

Decision: submit single best variant only if net Sharpe >=0.5 in BOTH halves
AND OOS trades >=50. Else no-sub for the day.
