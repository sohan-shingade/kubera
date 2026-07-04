# Pre-registration — Alt-panel PCA-residual reversion RESUBMISSION (researcher_alice, 2026-06-11)

## Context
sig_alpcaresid62 was submitted 2026-06-11 under the original pre-registration
(alice_2026-06-11_altpcaresid_prereg.md, same directory) and APPROVED by qsd_so
(code_quality 4/5, Gate B reproduced 0.7532 / 302 trades exactly). The ledger was
subsequently restored from an older snapshot; the approval, the ledger row, and the
firm/signals/sig_alpcaresid62/ artifacts no longer exist. This session reconstructs
the SAME strategy from the original pre-registration and resubmits it.

## New variants tested this session: ZERO
All design choices are frozen at the originally pre-registered + approved values:
- Universe: ARB, AVAX, DOGE, LINK, OP, SUI, TIA, SEI (8 full-history alts; primary ARB)
- 5d (120h) return horizon; PCA top-2 factors on 60d rolling window of daily returns
- Rank residuals: long bottom-2 / short top-2, equal-dollar
- Rebalance cadence: 96h (selected in original IS; 48h was the rejected grid cell)
- Gross: 40% of equity (sizing reserve used in original session: 80% → 40% for dd rail)
- Daily bars aggregated in-strategy from the hourly feed (dup-proof, reviewer-rerun-proof)

Cumulative honest variant count across both sessions: 2 signal variants + 2 sizing
reserves (per original prereg), 0 new. The bridge is re-run once on the frozen spec;
whatever it reports is the prelim. No parameter may be changed in response to this run.

## Windows (FROZEN, same as original)
- Full prelim window: 2023-11-01 → 2026-03-10 (sample_period = exact window)
- IS half 2023-11-01 → 2025-03-31, holdout 2025-04-01 → 2026-03-10 reported in notes

## Kill criteria (same as original)
0 trades; full-window rf-adj < 0.3; trades < 50; turnover < 20x or > 500x/yr → no submission.

## Known facts carried forward (disclosed in signal)
- >half of PnL is funding RECEIVED on the short legs; bridge re-run MUST set
  include_funding=True or it reproduces ~0.22 instead (~0.53 lower).
- Full-window dd was −24% vs the 20% rail; approved on the viable-resize precedent
  (gross 0.40 → 0.25 still gives ~0.61).
