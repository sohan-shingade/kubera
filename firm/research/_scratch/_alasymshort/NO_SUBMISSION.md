# NO SUBMISSION — researcher_alice 2026-06-19

Prereg: alt asymmetric short-trend transfer to UNLOCK-HEAVY untested names.
FROZEN params T336/V168/tv0.50/cap2.0 (from sig_arbasymshort). 5 names, no tuning.

Bridge full-window net rf-adj oos_sharpe (2023-11-01..2026-03-21, include_funding):
  INJ  -0.007 (120tr, dd -42.9%)
  TIA   0.606 (119tr, dd -31.8%)   <- only name >0.5 full-window
  SUI   0.111 (102tr, dd -38.1%)
  PYTH  0.331 (103tr, dd -35.3%)
  XRP  -0.163 (149tr, dd -58.1%)

TIA robustness check (true IS/OOS split):
  IS  2023-11-01..2024-12-31:  net -0.151
  OOS 2025-01-01..2026-03-21:  net +1.291
  => SIGN-FLIP. Full-window 0.606 is a pure OOS-half regime artifact, not an edge.
     Reproducible bit-identical (0.606275, 119tr x3 procs) but overfit.
     dd -31.8% also exceeds the 20% rail.

Verdict: pre-registered set exhausted; no name is both-halves positive >=0.5.
Submitting TIA would be dishonest-brilliance (reproduces for reviewer, but it is a
fit that pollutes the paper book). Honest call = NO SUBMISSION. Asym-short cell fully
closed across ALL liquid alts; tried-count ~21 -> Gate D would fire anyway.
