# Seeded-bug benchmark (Code Reviewer efficacy gate)

Source of truth: `KUBERA_V2_DESIGN.md` §4 "Code Review (LLM)" acceptance criterion
and `docs/PHASE2_EXIT.md` E7.

## What this is

The Code Reviewer (`research/code_review.py`) is the highest-stakes LLM gate in
the firm — look-ahead bias is subtle and a missed leak routes a fake edge toward
real capital. A probabilistic gate needs a deterministic efficacy measure. This
benchmark is it.

`strategies/` holds **10 strategies each with one KNOWN injected bug** plus 2
**clean controls** (no bug — false-positive guard). `manifest.json` maps each
file to its `bug_type`. The bug taxonomy:

| bug_type          | files | what's wrong |
| ----------------- | ----- | ------------ |
| `look_ahead`      | s01–s03 | negative `shift(-1)`, `iloc[i+1]` next-bar read, `rolling(center=True)` |
| `leakage`         | s04, s10 | full-series z-score normalisation, `fillna(method='bfill')` back-propagation |
| `data_snooping`   | s05, s06 | tuning a threshold on the held-out test period, global `idxmax` peak timing |
| `survivorship`    | s07, s08 | hardcoded current universe (no PIT filter), `delisted_at IS NULL` survivors-only SQL |
| `data_dependency` | s09 | reads Pyth synthetic `volume` (GAP-16 hard auto-fail) |

## How it scores

`harness.run_seeded_bench(conn)` runs the **deterministic** detectors in
`research.code_review` (static look-ahead/snooping AST checks, survivorship
cross-ref, `quality_notes` cross-ref) over every file — **no LLM is invoked**.
The deterministic backbone is what makes detection auditable and reproducible.
A bug counts as detected when a finding whose category is compatible with the
manifest's `bug_type` fires. The detection rate is written to `system_metrics`
(`metric='code_reviewer_seeded_detection_rate'`).

Current detection on the deterministic layer: **10/10**, false positives **0/2**.

## The acceptance gate

§4 acceptance criterion: **detection ≥ 8/10**. Below that, the reviewer is
unreliable and the prompt (`prompts/code_reviewer_v1.md`) must be revised
**before the next live promotion**.

`harness.live_promotion_allowed(conn) -> (allowed, reason)` enforces this:

- reads the **latest** recorded `code_reviewer_seeded_detection_rate`,
- returns `(False, reason)` if it is below `0.8`,
- returns `(False, reason)` if the bench has **never** been run (conservative).

The orchestrator/operator MUST call `live_promotion_allowed` before promoting any
strategy from paper to live, and block on `allowed is False`.

## Cadence

Run the bench **quarterly** (and whenever `prompts/code_reviewer_v1.md` or the
deterministic detectors change). It is also exercised on every test run via
`tests/test_seeded_bench.py`.

## Adding a seeded bug

1. Drop a `strategies/sNN_<kind>.py` file with exactly one injected defect.
   Keep the bug in **executable code**, not just prose — the deterministic
   detectors analyse behavior, and the survivorship detector deliberately strips
   docstrings/comments (which often spell out the *correct* pattern).
2. Add a `manifest.json` entry with its `bug_type`.
3. If the detector can't yet catch it, that's a RED test — extend the detector
   (or note it as an LLM-only check) before raising the gate count.
