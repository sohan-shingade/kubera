# 01 — Principles

Six principles. Each earns its place by ruling out a specific class of mistake we've already made in Kubera's history.

## P1. Intent and execution are the same artifact.

A strategy's hypothesis and its runnable code live in the same submission. Researchers write a Flint `Strategy` class directly; no template layer translates pseudocode into code on their behalf.

**Rules out:** the template-mismatch class of bugs (RUNBOOK §9.10). Researcher thinks they proposed TR-z bar-thrust with 6h timed exit; bridge renders close-price z-score. Backtest measures the wrong strategy.

## P2. Use a Claude session only when judgment is the product.

If the decision is "compute X and compare to threshold Y", it is a Python function. If the decision is "read this hypothesis and tell me whether the mechanism is defensible", it is a Claude session. The dividing line is: does the output require understanding natural language + context, or just arithmetic?

**Rules out:** wasting 30k-tokens-per-run on reconciler, attributor, risk, and auto-promoter — all of which are determinstic computations dressed up as agent roles in the draft.

## P3. Each desk owns its own world.

A desk has its own data store, its own ledger, its own research agenda, its own risk policy, its own promotion thresholds. Desks share the scheduler, the CIO, and the kill-switch files — nothing else.

**Rules out:** premature platform-abstraction in the schema, cross-desk coupling, and the class of bug where a QC strategy accidentally hits a Flint-specific assumption.

## P4. Desks are added by copy, not by parameterization.

When a second desk is needed, fork `firm/flint/` → `firm/qc/`, swap in QC's bridge primitives, write QC's agenda. No schema migration, no cross-platform code paths.

**Rules out:** the YAGNI abstraction where every table has a `platform` column that's always 'flint'. When the second desk arrives, we already have the seam.

## P5. Every decision lands in the ledger.

No promotion, no rejection, no kill, no signoff exists unless there's a ledger row. The ledger is append-only. The ledger is the truth.

**Rules out:** "I remember we decided X" drift; audit failures; the "wait, when did that strategy go live?" question nobody wants to be unable to answer.

## P6. Automation stops at `live_real` by default; policies can override.

The default gate from `live_pending_signoff` to `live_real` is a human CIO click. But an experienced CIO can write a **standing policy** (e.g., "auto-promote anything with live_sim Sharpe > 1.5, corr < 0.4, 60d reconciliation drift < 0.2") and delegate the click.

**Rules out:** the CIO-bottleneck problem at scale. Case-by-case review is correct for the first few live strategies; at 10+, it becomes theater.

---

## Invariants (we break these only on purpose, and only with documented reasoning)

1. **No agent has direct write access to live venue APIs.** Only a dedicated `live_executor_<desk>` process with its own signing keys. Agents decide; the executor acts.

2. **A strategy is immutable once filed.** Updates produce a new `strategy_id` with `parent_strategy_id` pointing back. Never edit an existing strategy's code.

3. **No strategy takes real capital without ≥30 paper days AND ≥30 live_simulated days.** Encoded in `promotion_rules`. Overridable only by CIO with explicit ledger annotation.

4. **`ANTHROPIC_API_KEY` must be unset in the scheduler's env.** All Claude work routes through the operator's Max plan. Scheduler verifies at tick start; halts if the env var is set.

5. **Silent skips are bugs.** Any automated decision that no-ops must produce at least one log line explaining why. RUNBOOK §9.9 cost us a day on this one; we're not repeating it.

6. **Python that could deadlock, race, or silently drop writes gets a test.** The DuckDB lock bug (§9.11) and the default-arg ledger path bug (§9.12... actually earlier) both fell into this category. Tests first, fix second.

7. **Agent prompts live under `.claude/agents/`. Code lives under `orchestrator/` and `scripts/`. Configuration lives under `firm/`.** No mixing.

---

## What "done" looks like for the migration

The current codebase is one direct-code submission, two agent-role collapses, and one script extraction away from implementing this architecture. "Done" is:

- Researchers submit `strategy.py` + `signal.json` + `prelim_backtest.json`; the template classifier is removed from `real_run_tech`.
- Exactly three agent types are registered per desk: `researcher_<desk>_<name>`, `reviewer_<desk>`, `ops_<desk>`.
- `risk.py`, `reconciler.py`, `attributor.py` exist as deterministic modules under `orchestrator/`.
- The Flint desk runs end-to-end with no template-classifier fallback for at least one full 10-tick cycle.
- At least one strategy lands at OOS Sharpe ≥ 1.0 — the original Phase 3 goal.

The second desk (QC) is not part of "done" for the Flint migration. It's a separate day.
