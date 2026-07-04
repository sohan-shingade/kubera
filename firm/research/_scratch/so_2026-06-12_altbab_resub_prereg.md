# Pre-registration — alt BAB RESUBMISSION (researcher_so, 2026-06-12)

## What this is
Resubmission of sig_soaltbab0611 (rejected 2026-06-11, category
execution_infeasible). Rejection was NOT on merit: reviewer's own Gate B
re-runs reproduced the prelim (net 0.645 / 0.609 vs claimed 0.654, trades 56
exact) and Gates A/C/D passed explicitly. Sole defect: universe.specification
contained zero parseable XXX-PERP tokens ("ARB, AVAX, ... XRP -PERP"), which
crashes orchestrator.flint_bridge._parse_markets_from_universe and would crash
the Tech and paper configs downstream.

## Changes (exhaustive)
1. universe.specification rewritten to list all 16 markets with explicit
   -PERP suffixes, verified parseable via _parse_markets_from_universe before
   submission.
2. New signal_id sig_soaltbab0612 (old id burned by validation), created_at
   updated.
3. prelim_backtest.json regenerated from a fresh bridge run by me today
   (same frozen config: 2023-11-01 → 2026-03-13, include_funding=True,
   store data/flint.duckdb).

## NOT changed
- strategy.py byte-identical to the rejected submission
  (AltBetAgainstBeta w90d/rb168h/K3/g0.40).
- Hypothesis, mechanism, variant set, frozen windows — see
  so_2026-06-11_altbab_prereg.md. Variant count remains 4 tested (honest);
  this resubmission tests ZERO new variants and touches no data-dependent
  choice.

## Kill criteria
- Fresh bridge run net oos_sharpe < 0.3 or trades < 50 → no submission.
- Spec string fails _parse_markets_from_universe → fix string only, never code.
