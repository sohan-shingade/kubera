# 08 — Migration Plan

From the current codebase (single-platform, template-bridge, 4 generic roles) to the platform-scoped firm architecture.

## Migration philosophy

**Incremental, not big-bang.** Every step keeps the system runnable. The template bridge stays functional until the direct-code path is fully proven. We never have a broken main branch.

**Schema migration is the riskiest piece.** SQL ALTER TABLE on an in-use SQLite DB works but needs careful testing. We'll migrate a fresh test DB first, verify all queries still pass, then migrate the production ledger in a controlled window.

## The 12-step migration

Each step has: preconditions, actions, verification, rollback. Numbered roughly by dependency — steps early in the list block steps later.

### Step 1. Add `platform` column to the ledger schema

**Preconditions:** Current ledger initialized. Scheduler stopped.

**Actions:**
1. Edit `orchestrator/ledger.py::SCHEMA` — add `platform TEXT NOT NULL DEFAULT 'flint'` to: agents, signals, strategies, rejections, transitions, sessions, promotion_rules, positions, paper_fills.
2. Write a migration function `migrate_to_platform_scoped(ledger_path)` that does the ALTERs on an existing DB.
3. Add indices: `(platform, role)` on agents, `(platform, status)` on signals, `(platform, stage)` on strategies.
4. Update `orchestrator/ledger.py` to seed platform='flint' on the default promotion_rules rows.

**Verification:**
- `pytest tests/ -v` — all existing tests still pass
- `sqlite3 firm/ledger.db "SELECT platform, COUNT(*) FROM signals GROUP BY platform"` returns all 'flint'
- Migration is idempotent (run twice, second run no-ops)

**Rollback:** Tables are copied to `_pre_platform_<ts>` before ALTERs. Drop new tables + rename back.

### Step 2. Add bridge read-side helpers for `strategy.py` submissions

**Preconditions:** Step 1.

**Actions:**
1. New function in `orchestrator/flint_bridge.py`: `validate_submitted_strategy(strategy_py_path) -> dict`. Runs Flint's `validate_strategy_code` and returns `{"valid": bool, "error": str|None, "class_name": str|None}`.
2. New function `run_prelim_backtest(strategy_py_path, config) -> dict`. Thin wrapper around `run_backtest` that also saves the result to a JSON path the researcher can reference in signal.json.
3. Keep `generate_strategy_code` and `classify_formula` alive for backwards compat — tagged with a `# DEPRECATED` comment.

**Verification:**
- `pytest tests/test_flint_bridge.py` — existing tests pass
- New tests: `test_validate_submitted_strategy_accepts_good_code`, `test_validate_submitted_strategy_rejects_bad_imports`, `test_run_prelim_backtest_saves_json`.

**Rollback:** Remove new functions; code falls back to template path only.

### Step 3. Extend `submit_signal` to accept direct-code submissions

**Preconditions:** Step 2.

**Actions:**
1. Update `orchestrator/__init__.py::submit_signal` to accept an optional `strategy_py_content` arg.
2. When `strategy_py_content` is provided, the orchestrator:
   - Writes it to `firm/signals/<sig_id>/strategy.py`
   - Calls `validate_submitted_strategy` — fail submission if invalid
   - Calls `run_prelim_backtest` if `config` is provided
   - Saves `prelim_backtest.json`
   - Stores paths in `signals.strategy_py_path` and `signals.prelim_backtest_path`
3. When `strategy_py_content` is NOT provided (legacy path), current behavior unchanged.

**Verification:**
- New test: `test_submit_signal_with_direct_strategy_py` — ensures full artifact set is filed
- Integration test: end-to-end researcher → qsd → tech using direct-code path
- Legacy test: `test_real_run_tech_processes_one_signal` still passes on template path

**Rollback:** Revert `submit_signal` diff.

### Step 4. Update `real_run_tech` to prefer direct-code when available

**Preconditions:** Step 3.

**Actions:**
1. In `real_run_tech`: for each approved signal, check `signals.strategy_py_path`.
2. If present and valid, copy to `firm/strategies/<strat_id>/strategy.py` and skip `generate_strategy_code`.
3. If absent (legacy signal), fall back to template generation as today.
4. Log which path was taken per strategy.

**Verification:**
- New test: `test_real_run_tech_uses_direct_code_when_present` — verify copy happens, no template call.
- Regression: legacy tests still pass.

**Rollback:** Revert the dispatch branch.

### Step 5. Update researcher agent prompt for direct-code submissions

**Preconditions:** Step 4.

**Actions:**
1. Rewrite `.claude/agents/researcher.md` to be `researcher_flint.md` — explicit Flint vocabulary, example Strategy class skeleton, mandate to produce `strategy.py` + `prelim_backtest.json`.
2. Update the researcher prompt in `orchestrator/scheduler.py` to:
   - Reference the new researcher_flint.md
   - Require the submission to include strategy.py
3. Add a (currently one-of-one) test: a mock researcher run that produces a valid direct-code submission.

**Verification:**
- Run scheduler with `--mock` mode and the new prompt; verify a submission lands with all three artifacts.
- Run with real mode for one tick, verify the researcher actually produces strategy.py (this is observational, not a pass/fail test).

**Rollback:** Revert prompt + researcher.md.

### Step 6. Update QSD prompt for direct-code review

**Preconditions:** Step 5.

**Actions:**
1. Rewrite `.claude/agents/qsd.md` to `qsd_flint.md` — add code-reading responsibilities + new rejection categories.
2. Add `prelim_not_reproducible` and `implementation_diverges_from_hypothesis` to the rejections.category CHECK constraint.
3. Add a schema migration for the new rejection categories.

**Verification:**
- Schema migration test: ensure new CHECK constraint accepts the new categories.
- Integration test: submit a signal where prelim stats claim OOS 1.5 but re-running the strategy.py gives 0.1 → QSD should reject with prelim_not_reproducible.

**Rollback:** Revert CHECK constraint.

### Step 7. Add `risk_flint` agent role and integrate with auto-promoter

**Preconditions:** Step 1.

**Actions:**
1. Create `.claude/agents/risk_flint.md`.
2. Register the role in `orchestrator/__init__.py::register_agent` — add 'risk' to the CHECK constraint (already there).
3. In `auto_promoter`, before any stage transition, call `evaluate_risk(strategy_id)` — which reads `firm/flint/risk_policy.yaml`, computes correlation/concentration against current live book, returns approve/veto.
4. For phase 3, `evaluate_risk` can be a synchronous Python function (not a claude session) — deterministic.
5. Create `firm/flint/risk_policy.yaml` with initial limits.

**Verification:**
- Unit test: risk_flint vetoes a strategy with correlation > 0.7.
- Integration test: auto-promoter respects the veto.

**Rollback:** Remove the `evaluate_risk` call from auto-promoter.

### Step 8. Reorganize signals/strategies directories by platform

**Preconditions:** Steps 1-4 stable.

**Actions:**
1. Move `firm/signals/` → `firm/flint/signals/`
2. Move `firm/strategies/` → `firm/flint/strategies/`
3. Update all path references in `orchestrator/` to use `firm/<platform>/...`
4. Move `firm/research_agenda.md` → `firm/flint/research_agenda.md`

**Verification:**
- All tests pass
- `kub strategy list` shows strategies correctly
- Dashboard reads from new paths

**Rollback:** Move back + revert path changes.

### Step 9. Update `kub` CLI for platform awareness

**Preconditions:** Step 8.

**Actions:**
1. Add `--platform <name>` flag to `kub agent register` (default: flint)
2. Add `kub strategy list --platform <name>`
3. Add `kub firm list`, `kub firm halt`, `kub firm resume`, `kub firm status`
4. Add `kub strategy approve-live <strat_id> --cio <name>`

**Verification:**
- CLI tests for each new command
- Smoke test: full workflow using only CLI

**Rollback:** Revert CLI diff.

### Step 10. Add `ops_flint` and `reconciler_flint` agents (lightweight)

**Preconditions:** Step 1. Doesn't depend on 5-9 conceptually but practically wants them.

**Actions:**
1. Create `.claude/agents/ops_flint.md` and `.claude/agents/reconciler_flint.md`.
2. Add dispatch branches in scheduler's tick:
   - ops runs every tick, scans paper/live strategies
   - reconciler runs once per day (check `sessions WHERE role='reconciler_flint'` last run timestamp)
3. Ops only alerts; doesn't pause or kill without CIO input in phase 3.
4. Reconciler writes `reconciler_reports` rows but doesn't yet block promotions (that comes in Step 11).

**Verification:**
- Synthetic paper session → reconciler generates a report
- Ops logs journal entry

**Rollback:** Remove dispatch branches.

### Step 11. Wire reconciler drift gate into auto-promoter

**Preconditions:** Step 10 running for at least 14 days (to collect real reconciler reports to validate against).

**Actions:**
1. In auto-promoter's paper→live_simulated gate: check latest reconciler_reports; if status='blocker' for that strategy, veto.
2. In auto-promoter's live_simulated→live_pending gate: same.
3. Dashboard shows recent reconciler reports in the strategy detail view.

**Verification:**
- Integration test: paper strategy with simulated drift → promoter doesn't advance
- Regression: strategy without drift promotes normally

### Step 12. Deprecate template bridge

**Preconditions:** Steps 2-6 live for at least 1-2 full successful runs (1+ strategy making it to paper from direct-code submission).

**Actions:**
1. Mark `classify_formula`, `generate_strategy_code`, all `_render_*` functions as `@deprecated`, add stderr warning when called.
2. Remove the default template-path fallback in `real_run_tech`; make direct-code mandatory.
3. Delete the template tests that test specific render outputs (keep classify_formula tests as regression guardrails).
4. Document removal in CHANGELOG and in RUNBOOK.

**Verification:**
- Run a full phase with templates forbidden — ensure all new strategies use direct-code.
- No rendering-mismatch bugs can occur.

**Rollback:** Restore templates from git history. But only justified if the direct-code path has a systemic issue.

---

## Things we'll NOT migrate (intentional scope cuts)

- **`qt_flint` as a separate agent.** Merged into `qsd_flint` for phase 3. Split when qsd's token burn on code review exceeds 30% of its total.
- **`feature_flint` library.** Not built until two researchers duplicate the same feature computation.
- **`live_executor_flint`.** Not built until a strategy actually reaches `live_pending_signoff`. That's stages away.
- **`attributor_flint`.** Schema is in place (attribution_reports table); agent prompt drafted but not wired. Add once we have > 1 live_real strategy to attribute.
- **QuantConnect firm.** Entirely deferred. The architecture supports it; we build it when Flint firm is proven.

## Rough sequencing and timing

Week 1: Steps 1-4 (schema + direct-code path). Smoke test: a hand-crafted signal with a direct-code strategy makes it through Tech.
Week 2: Steps 5-6 (researcher + QSD prompts). Real run: researchers submit direct-code submissions. Measure reproducibility gap.
Week 3: Steps 7 (risk). Real run: a strategy that would auto-promote gets vetoed by risk. Manual testing OK; start building the test harness.
Week 4: Steps 8-9 (reorganize + CLI). Observation: no functional change, purely organizational.
Week 5-6: Steps 10-11 (ops + reconciler wired). By now we should have at least one strategy in paper_trading to test drift detection on.
Week 7+: Step 12 (deprecate templates). Only when direct-code path has multiple successful end-to-end runs.

Total: 6-8 weeks for a full migration if done concurrent with other work. Can compress to 2-3 weeks if focused (no other Kubera work).

## The safe commit checkpoints

Git commits should be at least this granular:
- After Step 1: schema + migration in place, tests pass.
- After Step 3: direct-code submission path works end-to-end via unit tests (no real researcher yet).
- After Step 6: first real-mode run with direct-code researcher + qsd. Document the results.
- After Step 8: ledger+directory fully reorganized. Dashboard adjusted.
- After Step 11: reconciler drift gating live.
- After Step 12: template bridge deleted.

Each of these is a reasonable place to pause migration and take other work.

## What would prompt aborting the migration

- Step 6: researcher can't reliably produce valid Flint Strategy code (fails AST validation > 50% of the time).
  - Response: rethink the prompt. Consider giving researchers a Strategy template (starter skeleton) as a file they modify, rather than writing from scratch.
- Step 11: reconciler produces spurious drift alerts (too many false positives).
  - Response: loosen thresholds, refine loop logic.
- Step 12: direct-code submissions still produce lower-quality strategies than template submissions.
  - Response: this is the worst-case outcome. Investigate WHY. The direct-code path should be strictly better. If it's worse, the prompts or framework scaffolding is wrong. Fix before deprecating.

## Handoff artifacts

At each step completion, the engineer writes:
- A commit with a meaningful message
- A paragraph in `docs/architecture/migration-log.md` noting what was done, what broke, how long it took
- If tests were added: test count delta

This creates a record that the next person (including future you) can read to understand the state of the migration.
