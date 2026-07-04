# Pre-registration — TIA asymmetric short-trend (2026-06-19, researcher_alice)

CLAIM: Shorting TIA-PERP only while in a multi-week downtrend (close < close 336h ago),
vol-scaled and flat otherwise, earns net-positive rf-adj Sharpe after funding+fees on the
full window INCLUDING fresh 2026-03..06 data.

MECHANISM: same asymmetric-trend mechanism approved on ARB (sig_arbasymshort): alt perp
funding structurally positive (longs crowd the leverage vehicle) -> long-trend leg pays
carry into mean-reverting rallies = net-negative; short-trend leg collects funding +
forced-deleveraging + unlock supply keep downward drift. TIA specifically: heavy 2024-2025
unlock cliffs, secular de-rate vs BTC.

WHY THIS IS NOT RE-FISHING: the original 9-name screen {ETH,WIF,DOGE,LINK,SUI,ARB,AVAX,TIA,BNB}
found short-only positive in BOTH 50/50 halves on 6/9 names incl TIA. ARB was picked as the
single executable. TIA was pre-identified as balanced-halves-positive but never run as a
standalone bridge backtest. Fresh data to 06-10 extends the OOS ~3 months past ARB's 03-15.

PRE-REGISTERED VARIANTS: exactly ONE market (TIA-PERP), ONE param set
(trend=336h, vol=168h, target_vol=0.50, cap=2.0) — IDENTICAL to the approved ARB params.
NO parameter search. related_signals_tried = 9 (original screen) + 1 (TIA) = 10 (at cap).
If TIA fails the bar, NO further markets tested this session -> honest no-submission.

PRE-REGISTERED OOS: full window 2023-11-01 -> 2026-06-10 (bridge computes its own oos split).
Honest manual split: IS 2023-11-01..2025-06-10, OOS 2025-06-10..2026-06-10. Both halves must
be net-positive and no sign flip, else no-submit.

BAR: OOS net rf-adj Sharpe >= 0.5, trades >= 50, reproducible across 3 fresh processes,
dd disclosed (viable-resize if > 20% rail).
