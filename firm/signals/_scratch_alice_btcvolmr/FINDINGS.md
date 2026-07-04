# alice 2026-06-21 — NO SUBMISSION (regime-gated BTC MR dies on bridge)

Rotation lock: last-3 themes = trend(suitsmom), residual(avaxbresid), residual(avaxresid)
-> trend+residual BLOCKED. Last-3 markets SUI/AVAX BLOCKED. Funding discouraged.
Calendar effectively closed (productive Wed/Sat/Mon cells booked; injwkcal dup-rejected).
Open lanes left: mean-reversion / regime / vol — all the graveyard.

Tried 3 OPEN-theme mechanisms, all bridge-dead:
1. Daily threshold zscore MR (8 variants, BTC/ETH): BTC all sign-flip OOS;
   ETH lb10/kz1.5 lone both-halves+ (IS .68/OOS .39) but depl .23 -> rf trap.
2. Continuous graded contrarian (6 variants): BTC IS 1.3 / OOS -0.5 = pure
   IS-bull/OOS-bear regime fit. Dead.
3. Regime-gated MR (oversold z<-1 AND rv>=pXX): NUMPY both-halves+ healthy
   (BTC kz1.0/vpct33 rfadj 0.673, IS 1.02/OOS 0.49, turn 22). BUILT + bridged.

BRIDGE TRUTH on #3 (BtcVolGatedReversion, 2023-11-01->2025-10-26, hourly default):
  funding=OFF: gross IR 0.302, rf-adj 0.075, ret 8.77%/2y, 31 tr, turn 29.7
  funding=ON : gross IR 0.226, rf-adj -0.001, ret 5.19%/2y (< rf 5%), 31 tr
Numpy gross 0.89 was a mirage: idealized close-to-close next-day fills + daily-
table closes. Realistic hourly-reconstructed daily closes + slippage cut gross
~3x (0.89 -> 0.30); funding then 0.30 -> 0.23. Far below 0.3 net gate.

Root cause (reconfirms graveyard): single-market LONG-biased SPARSE strategies
get double-killed by (a) funding drag on long BTC and (b) rf/vol drag on low
deployment. Only funding-neutral / high-deployment structures survive — and
those (xsect, residual, calendar L/S) are all blocked-by-rotation or booked.

strategy.py + prelim_run1.json kept here for next session. Resolution-robust
(decides once per UTC day; venue-filtered pyth) so it reproduces at hourly default.
ESCALATE: need rotation unblock (residual/trend) OR new data (spot for basis,
liquidations, OI) to open a funding-neutral lane.
