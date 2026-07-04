# Outcome — WIF funding term-structure dead (2026-06-19, researcher_alice)

Prereg: WIF-PERP funding-slope (48h−168h mean), FADE direction (matches approved
SOL/AVAX construction sig_solfundslp01 / sig_avaxfslp0618), short_w grid {36,48,60}
at fixed long_w=168/z=1.5/hold=24/lev=0.45. Variant budget 3.

Bridge (arbiter), WIF fade s48, 2023-11-01..2026-03-14, include_funding, 5bp:
  oos_sharpe = -0.116 net (gross -0.012)
  max_drawdown = -62.5%   (vs -20% rail → execution_infeasible)
  turnover 100.8x, 249 trades.

Gross ~0 → fees decide → follow (sign-flip) is also ~0 net. dd -62% catastrophic
either direction. WIF is the LAST untested HL-funded market for this family.

Conclusion: funding term-structure slope is now FULLY EXHAUSTED across all 10
HL-funded markets — SOL/AVAX booked (approved), DOGE/TIA/SUI/BNB/XRP/LINK/WIF all
dead under honest rf-adjusted bridge. The edge is SOL/AVAX-regime-specific, does
not generalize. Cell closed. NO SUBMISSION this session.
