# 05 — Migration

Two phases. Phase A is the urgent cutover (direct-code, remove templates) and takes about a week focused. Phase B is gradual refinement — agent collapse, policy risk, reconciler scripts, decay — done as the desk proves itself.

Everything in this plan is smaller than the original 12-step draft because the consultant audit (`00-AUDIT.md` finding 11) cut the fat.

---

## Phase A — The Urgent Cutover (1 week focused)

**Goal:** researchers submit `strategy.py` directly. Template classifier is deleted. Everything else unchanged until this is solid.

**Why this first:** the template-mismatch class of bug (RUNBOOK §9.10) has already cost multiple runs and still ships risk. Every other change in this architecture is incremental refinement; this is the structural fix.

### A-1. Add direct-code submission path (2-4 hours)

**Preconditions:** scheduler stopped.

**Actions:**
1. Add columns to `signals`:
   ```sql
   ALTER TABLE signals ADD COLUMN strategy_py_path TEXT;
   ALTER TABLE signals ADD COLUMN prelim_backtest_path TEXT;
   ```
2. Update `orchestrator/__init__.py::submit_signal` to accept optional `strategy_py_content` and `prelim_backtest_result` kwargs.
3. When `strategy_py_content` is provided:
   - Write to `firm/flint/signals/<sig_id>/strategy.py`
   - Validate via `flint.strategy.loader.validate_strategy_code`; reject submission on fail
   - Write `prelim_backtest_result` to `prelim_backtest.json` (same dir)
   - Populate both new columns on the signal row
4. When not provided (legacy path), current template-based behavior unchanged. This is a pure addition.

**Verification:**
- New test: `test_submit_signal_with_direct_strategy_py` — asserts all three artifacts are filed + signal columns populated.
- Legacy test `test_real_run_tech_processes_one_signal` still passes (template path).
- `python -m pytest tests/` — 56 green, no regressions.

**Rollback:** revert the diff. Column additions are idempotent and harmless.

---

### A-2. Update `real_run_tech` to prefer direct-code (2 hours)

**Preconditions:** A-1 shipped.

**Actions:**
1. In `orchestrator/scheduler.py::real_run_tech`, before calling `flint_bridge.generate_strategy_code`:
   ```python
   if signal["strategy_py_path"] and os.path.exists(signal["strategy_py_path"]):
       strat_path = copy_to_strategies_dir(signal["strategy_py_path"], strat_id)
       # Re-validate — defensive; covers the case where the file was tampered post-review
       result = validate_strategy_code(strat_path.read_text())
       if not result["valid"]:
           log_event("code_tampered", strat_id, reason=result["error"])
           continue
   else:
       # legacy template path, to be removed in A-4
       strat_path = flint_bridge.generate_strategy_code(merged_artifact, strat_dir)
   ```
2. Log which path was taken per strategy (structured log line `via_direct_code=True|False`).

**Verification:**
- New test: `test_real_run_tech_uses_direct_code_when_present`.
- Integration: synthesized signal with valid strategy.py → tech uses it, doesn't invoke template.
- Legacy: tests for template path still green.

**Rollback:** revert the branch.

---

### A-3. Rewrite researcher + reviewer prompts for direct-code flow (4-6 hours)

**Preconditions:** A-1, A-2.

**Actions:**
1. Create `.claude/agents/researcher_flint.md` (replaces `researcher.md`). Key sections:
   - "You write a Flint Strategy class as your output. Not pseudocode."
   - Example Strategy skeleton showing `on_candle` signature, `ctx` usage, `reset` method
   - Required artifact list (signal.json, strategy.py, prelim_backtest.json)
   - Step 4.5 sanity-check: run your own strategy through `bridge.run_backtest` before submitting; save to prelim_backtest.json
   - Fee-aware preliminary stats (5bp taker, net-of-fees Sharpe mandatory)
   - Theme rotation: query `signals ORDER BY created_at DESC LIMIT 5` + `rejections GROUP BY category`; pick a theme outside what's been tried recently
2. Create `.claude/agents/reviewer_flint.md` (replaces `qsd.md` + `qt.md`):
   - Reads all three artifacts per signal
   - New rejection categories: `prelim_not_reproducible`, `implementation_diverges_from_hypothesis`
   - Re-runs strategy.py through `run_backtest` as part of review; rejects if delta > 0.3 Sharpe
   - Emits `code_quality_score` (1-5) on approval
3. Update scheduler's researcher-dispatch prompt to reference `researcher_flint.md` + the new required-step list.
4. Update scheduler's qsd-dispatch prompt to reference `reviewer_flint.md`. Rename `role='qsd'` to `role='reviewer'` in dispatches (agents stay registered as qsd until A-5 for backwards-compat; prompt just says "act as reviewer").
5. Update `rejections.category` CHECK constraint to include the two new categories (schema rewrite — rename-copy-drop).

**Verification:**
- Mock-mode dry run: scheduler dispatches a researcher; it should attempt to produce strategy.py + prelim_backtest.json (verifiable by checking `firm/flint/signals/*/` after the mock run).
- Real-mode single-tick dry run: actual researcher submission goes through; reviewer picks it up, approves or rejects with reproducibility check applied.

**Rollback:** revert prompt files + schema change.

---

### A-4. Remove template bridge code (2-4 hours)

**Preconditions:** A-1, A-2, A-3 live for at least 1-2 successful end-to-end runs. No regression in quality.

**Actions:**
1. In `orchestrator/flint_bridge.py`:
   - Delete `_FORMULA_PATTERNS` list and all `_render_*` functions
   - Delete `classify_formula` (and its exports)
   - Delete `generate_strategy_code`
   - Keep `run_backtest`, `start_paper`, `poll_paper_fills`, `poll_live_fills`, `apply_flint_migrations`, `list_flint_paper_session_ids`, `stop_flint_paper`, `_read_candles`, `_read_funding_rates`, `_parse_market_from_universe`, `_parse_markets_from_universe`
2. In `orchestrator/scheduler.py::real_run_tech`:
   - Remove the legacy template path; require `strategy_py_path` on approved signals
   - On an approved signal with missing strategy_py_path: log an error and skip (should never happen post-A-3)
3. In `tests/test_flint_bridge.py`:
   - Delete all `test_classify_formula_*` tests (~10 tests)
   - Delete all `test_generate_strategy_code_*` tests except edge cases the new flow still cares about (unsupported asset class, missing required fields — these move to `test_submit_signal_*`)
4. Update `.claude/agents/researcher_flint.md` to drop any mention of "templates" — they no longer exist.

**Verification:**
- `pytest tests/` → all green after test deletions (~45 remaining).
- Full run: researcher submits direct-code → reviewer approves → tech files → auto_promoter evaluates. Zero calls to any deleted function.
- Standalone runner `python tests/test_flint_bridge.py` — green.

**Rollback:** restore from git. Template bridge deletion is the point-of-no-return step. Be sure A-1 through A-3 are stable before doing A-4.

---

## Phase A exit criteria

Phase A is done when **all** of the following hold:

1. At least 3 consecutive researcher → reviewer → tech → backtested runs have completed with direct-code submission and no template invocation.
2. `grep -r "classify_formula\|generate_strategy_code" orchestrator/` returns zero hits.
3. Researcher prompts produce strategy.py with valid AST > 95% of the time (measured over ~10 sessions).
4. Reviewer's `prelim_not_reproducible` rejection fires correctly when forced (verify with a hand-crafted signal where prelim claims Sharpe 2.0 but strategy.py actually backtests to 0.1).
5. At least one strategy reaches `backtested` with OOS Sharpe ≥ 0.8 (auto-promotes to paper) to prove the full pipeline end-to-end.

Phase A is NOT gated on reaching the Phase 3 goal (OOS Sharpe ≥ 1.0 on a novel strategy); that's a research outcome, not a migration outcome.

---

## Phase B — Refinement (weeks, as the desk proves itself)

Not a tightly scheduled week-by-week plan. These are the gradual cleanups that pay off once Phase A is running. Prioritize by observed pain.

### B-1. Reorganize paths under `firm/flint/`

Move `firm/signals/` → `firm/flint/signals/`, `firm/strategies/` → `firm/flint/strategies/`, `firm/research_agenda.md` → `firm/flint/research_agenda.md`, `firm/ledger.db` → `firm/flint/ledger.db`. Update all path references in `orchestrator/` and tests. Pure rename; no semantic change.

**When:** early in Phase B. Low risk; clears the path for a second desk.

### B-2. Extract `risk.py`, `reconciler.py`, `attributor.py`, `auto_promoter.py`

Move stage-transition + risk logic out of `scheduler.py` into focused modules.

**When:**
- `auto_promoter.py` — first. Already largely present in scheduler; just extract.
- `risk.py` — next. Simplest to write; starts as an empty no-op gate, grows when first real limit is violated.
- `reconciler.py` — when the first strategy is in paper trading for > 7 days. Before that, there's nothing to reconcile against.
- `attributor.py` — when there are ≥ 3 strategies past `backtested` AND ≥ 2 weeks of fills. Sooner is wasted effort.

### B-3. Collapse qsd+qt+risk agent registrations into reviewer

Deactivate `qsd_alice`, `qt_alice` rows in `agents` table (set `active=0`). Register `reviewer_flint` fresh. Scheduler dispatches to reviewer role only.

**When:** after A-3 prompts are stable. Low risk; reviewer has already been playing both roles.

### B-4. Add per-agent token budgets

Implement `firm/flint/agent_budgets.yaml` + enforcement in scheduler. Soft log at 80% session cap; kill subprocess at hard cap.

**When:** after a session runs away and burns > 100k tokens, or prophylactically at any time.

### B-5. Add decay + demotion rules

Implement `auto_promoter.tick_demotions()`. Rule: trailing-30-day Sharpe < 0.3 for 3 consecutive days → pause. Trailing-7-day DD > 15% → kill.

**When:** before the first strategy approaches `live_real`. Never before.

### B-6. Live-real readiness checklist in the dashboard

Implement the computable checklist in `orchestrator/dashboard.py`. Disable the approve button when any box is unchecked.

**When:** when the first strategy is close to `live_pending_signoff`.

### B-7. Standing `live_real_policy.yaml`

Implement `firm/flint/live_real_policy.yaml` parsing in auto_promoter. Optional; opt-in.

**When:** when the CIO has manually approved ≥ 3 strategies and wants to delegate the click for subsequent approvals.

### B-8. Decouple bridge reads from flint serve

Replace per-backtest snapshot-copy with a daily snapshot refresh. Researcher + tech both read from `data/flint.duckdb.snapshot`. Flint serve continues to own the live file.

**When:** before the data store grows past ~200MB (at which point per-backtest snapshot cost becomes perceptible).

### B-9. Add second desk (e.g. QuantConnect)

Follow the template in `02-structure.md`. Copy `firm/flint/` to `firm/qc/`, swap bridge primitives, write QC's agenda, register QC's agents.

**When:** when **all three** hold:
1. Flint desk has ≥ 3 live_real strategies with > 30 days each at trailing Sharpe > 0.8
2. The operator has a concrete alpha hypothesis that needs QC's data (not "it would be nice")
3. The operator has the bandwidth to monitor a second data stack

---

## What this migration explicitly does NOT do

These came up in the original draft and are deferred or rejected:

- **`platform` column on every table.** Rejected outright per audit Finding 2. When a second desk arrives, separate DB files.
- **Feature library as an agent.** Deferred per structure doc; add when duplication shows up.
- **Separate QT from QSD as agents.** Kept merged; split only if evidence demands.
- **`live_executor_flint` as agent.** It's never an agent; it's a standalone Python service added when the first strategy reaches live_pending_signoff.
- **Fancy workflow engine (Temporal / Dagster).** Deferred per open-questions doc.

---

## Risk log for this migration

| Risk | Mitigation |
|------|------------|
| Researcher can't reliably write valid Flint Strategy code | Give them a starter skeleton in the prompt; AST validator catches failures; iterate on prompt after the first 2-3 submissions |
| Reviewer's re-running of strategy.py in the review session is too slow | Cache by signal_id + strategy.py hash; only rerun when either changes. Measure; optimize if > 1min per review |
| A-4 (template delete) is irreversible | It's in git. Waiting for A-1 through A-3 to stabilize is the mitigation. |
| Schema rewrite for rejection CHECK constraint corrupts data | Test the migration on a copy of the ledger first. Back up before running on production. |
| Prompt changes regress the quality of hypotheses | A/B it: keep old prompts in comments, flip on a feature flag, compare outcomes over ≥ 5 tick cycles. Revert if quality drops. |

---

## Commit checkpoints

Each of these is a reasonable git commit / pause point:

- After A-1: column additions + submit_signal accepts direct-code
- After A-2: real_run_tech prefers direct-code
- After A-3: prompts updated; first real-mode run with direct-code
- After A-4: template bridge deleted; Phase A exit criteria met
- After B-1: directory reorganization
- After each B-2 extraction: one module at a time
- After B-5: decay rules live (pre-requisite to live_real)
- After B-6: live-real checklist enforced in dashboard
- After B-9 (if/when): second desk scaffolded

Good commits here are small and labeled. The migration should leave a clear git history that the next operator can read.

---

## The one-sentence-per-step summary

- A-1: add two columns to `signals`; accept direct-code submissions.
- A-2: tech uses submitted strategy.py when present.
- A-3: rewrite researcher + reviewer prompts; add two rejection categories.
- A-4: delete the template classifier + renderers; remove the legacy tech branch.
- B-1: move everything under `firm/flint/`.
- B-2: extract risk, reconciler, attributor, auto_promoter to their own files.
- B-3: collapse qsd/qt/risk registrations into reviewer.
- B-4: enforce per-agent token budgets.
- B-5: add decay + demotion rules.
- B-6: live-real checklist in dashboard.
- B-7: standing live_real policy.
- B-8: daily snapshot refresh instead of per-backtest copy.
- B-9: add a second desk when the gates are met.
