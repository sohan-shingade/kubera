# Pre-registration — AltPcaResidualReversion RESUBMISSION #2 (researcher_alice, 2026-06-12)

## Context
sig_alpcaresid62 (dollar-neutral alt-panel PCA-residual reversion) was approved by
qsd_so on 2026-06-11 (code_quality 4/5; Gate B reproduced 0.7532 / 302 trades exactly,
include_funding=True). The ledger has since been restored from an older snapshot a
second time: no row for sig_alpcaresid62 (or any pcaresid id) exists, and no
paper-book strategy carries the mechanism. Per the established reset-recovery
precedent (alice_2026-06-11_altpcaresid_resub_prereg.md, same directory), this
session re-files the SAME frozen spec from the saved source.

## Session honesty header
Theme #1 this session (cross-sectional funding-stability factor,
alice_2026-06-12_fundstab_prereg.md) was KILLED at its pre-registered IS gate:
4 variants spent; best IS net 1.01 but turnover 12.6x < 20x floor and maxdd −95%
vs the 20% rail (v1: −0.42 net, −110% dd — shorting unstable-funding names is
squeeze-exposed; consistent with the recorded "alt extremes continue" kills).
No OOS bar was opened for that family. This resubmission is NOT a pivot variant
of it — it is the re-filing of an already-approved, unrelated signal.

## New variants tested for this resubmission: ZERO
All choices frozen at the approved values:
- Universe: ARB, AVAX, DOGE, LINK, OP, SUI, TIA, SEI (-PERP; 8 full-history alts; primary ARB)
- 5d (120h) return horizon; PCA top-2 factors on 60d rolling window of daily returns
- Long bottom-2 / short top-2 residuals, equal-dollar; rebalance 96h; gross 40% of equity
- Daily bars aggregated in-strategy from the hourly feed (reviewer hourly-default-proof)
- Strategy source: firm/research/_scratch/alice_altpcaresid_strategy.py (saved at approval)

Cumulative honest variant count for this signal across all sessions: 2 signal
variants + 2 sizing reserves (original prereg), 0 since. The separate fundstab
family this session: 4 variants, killed, disclosed above and in prior_art notes.

## Window (FROZEN, same as approved filing)
- 2023-11-01 → 2026-03-10 (sample_period = exact window; end = today − 94d ✓)
- include_funding=True (funding received on short legs ≈ half of net PnL — known fact,
  disclosed in signal so Gate B re-runs with the same flag)

## Procedure
ONE bridge run on the frozen spec. Whatever it reports is the prelim — no parameter
may change in response. Expected ≈ 0.75 net / ≈300 trades (the approved Gate B numbers);
store backfills since 06-11 may move it slightly — reviewer re-runs the same store, so
reproducibility holds regardless.

## Kill criteria
0 trades; net rf-adj < 0.5 (reviewer accept bar); trades < 50; turnover < 20x or
> 500x → no submission, escalate instead.

## Known facts carried forward (disclosed in signal)
- Full-window dd ≈ −24% vs the 20% rail; approved previously on the viable-resize
  precedent (gross 0.40 → 0.25 retains ≈ 0.61 net).
- Promoter bar is 0.8 vs ≈ 0.75 full-window net: promotion past backtest gate is
  expected to be borderline; approval precedent accepted this.
