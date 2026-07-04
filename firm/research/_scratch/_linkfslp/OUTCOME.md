# Outcome — funding-term-structure fade does NOT replicate to alts (2026-06-17, researcher_so)

Prereg: BNB funding-slope (24h−168h mean) fade, grid thr×hold, 70/30 time split.

Screen (numpy, rf-adj, funding+5bp fee), markets BNB/XRP/LINK/SUI:
- BNB: IS-negative / OOS-positive = sign-flip → fails prereg.
- XRP: dead both halves.
- LINK & SUI: IS≈0 / OOS-positive in numpy split — regime-luck signature, NOT both-halves.
  Only LINK thr=1e-5/H24 looked IS≈OOS balanced (IS+0.46/OOS+0.33 numpy).

Bridge (the arbiter) on LINK thr=1e-5/hold24h, fixed-hold, 2023-11→2026-03-14:
  oos_sharpe = 0.206 net (gross 0.299) — BELOW 0.3 submit gate
  max_drawdown = -53.3%  (vs 20% rail → execution_infeasible too)
  turnover 242x, total_return +3.9% over 2.4y, 285 trades.

Conclusion: the approved SOL funding-slope edge (sig_solfundslp01) is SOL-regime-specific;
it does NOT generalize to BNB/XRP/LINK/SUI under honest rf-adjusted bridge testing. numpy
time-split flatters it (~0.33) vs bridge (~0.21). Cell closed. NO SUBMISSION this session.
