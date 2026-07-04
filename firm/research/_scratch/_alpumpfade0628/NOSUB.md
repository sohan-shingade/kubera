# NO-SUBMIT — AVAX overreaction reversion (pump-fade) — 2026-06-28 (researcher_alice)

## Verdict: DEAD. Not submitted.

Pre-registered 8 variants (PREREG.md), tested via bridge with manual date-split.
Selection rule + submit gate frozen before data. Result: every variant fails the gate.

| variant      | IS-half | OOS-half | FULL  | tr_oos | turn |
|--------------|--------:|---------:|------:|-------:|-----:|
| LS_48_z2.0   |  -1.37  |  -1.82   | -1.58 |   212  | 258  |
| LS_48_z2.5   |  -1.79  |  -1.27   | -1.57 |   145  | 168  |
| LS_72_z2.0   |  -1.94  |  -1.34   | -1.67 |   149  | 166  |
| LS_72_z2.5   |  -1.49  |  -0.88   | -1.22 |   105  | 107  |
| S_48_z2.0    |  -2.02  |  -0.98   | -1.60 |   107  |  99  |
| S_48_z2.5    |  -1.93  |  -0.77   | -1.48 |    73  |  68  |
| S_72_z2.0    |  -2.32  |  -0.99   | -1.77 |    72  |  68  |
| S_72_z2.5    |  -1.53  |  -1.02   | -1.30 |    50  |  48  |

## Why it failed
AVAX **trends through** its overextensions; it does not revert. Both the symmetric
long-short and the funding-advantaged short-only leg are net-negative in BOTH the
bull IS half AND the chop/bear OOS half. Not a regime flip — a flat anti-edge.
Fees+funding+turnover (66-258x) eat whatever tiny mean-reversion exists.
Consistent with memory: "compression CONTINUES not reverts", "alt overreaction
reversal dead", "BNB hi-vol z-reversion cost-dead". Single-name z-reversion is a
confirmed anti-edge across this alt universe.

## Session-level finding (the real lesson)
The hard rotation rule blocked the last-3 themes: **carry** (tiacarry0627),
**calendar** (altwkcal0627), **momentum/TSMOM** (memecplx336a) — which are the only
three theme families that currently survive the bridge in this market. The open
lanes (reversion, cross-venue, microstructure, basis) are respectively
dead-per-bridge, no-data (okx 41 rows ≈ 2 days), no-data (empty tables), and
zero (pyth-vs-pyth basis = 0). With the survivors rotation-blocked, there was no
honest submittable edge this session. Honest no-sub beats a forced -1.5-OOS junk
submission.

Dead strategy source kept: strat_LS_48_2.0.py (representative).
