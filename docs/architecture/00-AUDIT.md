# 00 — Audit of the Initial Architecture Proposal

**Auditor role:** External quant consultant, dispatched to review the Kubera architecture plan before commit.
**Date:** 2026-04-21
**Artifacts reviewed:** `docs/architecture/{README, 01-vision, 02-org, 03-dama, 04-pipeline, 05-platform-firms, 06-ledger, 07-governance, 08-migration, 09-open-questions}.md`, current codebase (`orchestrator/scheduler.py`, `orchestrator/flint_bridge.py`, `firm/ledger.db`).

**Verdict:** the direction is correct — direct-code submission kills the template-mismatch class of bug and is the right next move. The **execution of the plan is over-engineered for current scale.** Without changes, Kubera would spend 3 months building the abstractions of a 50-person quant firm while actually operating with 1 human + a handful of Claude subagents. Below are the material findings, ordered by cost.

---

## Finding 1 — Too many agent roles for the scale

**Evidence:** `02-org-structure.md` lists 9-11 roles per desk (researcher × N, feature, qsd, qt, risk, tech, infra, ops, auto-promoter, reconciler, attributor).

**Why this is wrong:** Real quant firms have this granularity because PhD researchers can't run a K8s cluster, quants can't write FIX parsers, and risk managers legally must be distinct from traders. **None of that applies to Claude subagents.** A subagent prompted to be a "reviewer" can read both research rigor AND code quality in one pass at 40k tokens — cheaper than two separate sessions at 30k each AND a coordination row between them.

A single operator running Claude Code shouldn't maintain 10 prompt files. Each file drifts, gets stale, grows inconsistencies with its siblings. **Prompt surface area is a tax you pay on every iteration.**

**Recommendation:** Collapse to **4 agent types per desk**:
- `researcher` (×2-3 instances) — produces signal.json + strategy.py + prelim_backtest.json
- `reviewer` — merges qsd + qt; reads research + code in one session
- `ops` — merges infra + ops + reconciler; watches data/serve health, live strategies, drift detection
- `cio` — human, unchanged

Kill: `feature`, `qt`, `risk` (as an agent — becomes a Python policy function), `reconciler` (becomes code in ops), `attributor` (becomes a weekly Python report), `infra` (folded into ops), `auto-promoter` (already not an agent; the doc confused this).

Net reduction: ~60% fewer prompts to maintain, ~50% fewer distinct session types to debug.

---

## Finding 2 — Platform column on 9 tables is YAGNI

**Evidence:** `06-ledger-and-interfaces.md` proposes `ALTER TABLE … ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint'` on agents, signals, strategies, rejections, transitions, sessions, promotion_rules, positions, paper_fills.

**Why this is wrong:** Kubera has **exactly one platform** (Flint). The QuantConnect firm is explicitly deferred in the plan — "we build it when Flint firm is proven" per `05-platform-firms.md`. Adding a discriminator column to every table, an index on every query, and a filter clause in every planner before the second platform exists is the canonical **premature generalization** anti-pattern.

There's also a simpler answer hiding in plain sight: **when a second platform arrives, give it its own database file**. `firm/flint/ledger.db` + `firm/qc/ledger.db` — two databases, one orchestrator process. SQLite is file-cheap; coordination across tables within one DB is not simpler than coordination across two DBs (it's actually harder — cross-table FKs become cross-platform coupling).

**Recommendation:** Do not add the `platform` column. When the second platform lands:
1. Copy `firm/flint/` → `firm/qc/`, init fresh schema.
2. The scheduler iterates over `firm/*/ledger.db` and tick-dispatches per DB.
3. The CIO dashboard unions views across the databases for the aggregate screen.

This defers work that may never need to happen and keeps current SQL simple.

---

## Finding 3 — "Holding company" framing is grandiose and misleading

**Evidence:** README.md + 01-vision repeatedly frame Kubera as "a holding company that operates one full quant firm per trading platform". `02-org` talks about "Kubera Holding Co.", each platform as a separate "firm".

**Why this is wrong:** Kubera is **a single system operated by one human**. A "holding company" implies entities with independent legal personality, separate balance sheets, M&A capital allocation. None of that exists here. It's pure vocabulary inflation, and that vocabulary will infect code: `holding_ledger.db`, `class HoldingCompany`, `firm.as_holding_subsidiary()`. Every one of those is an abstraction paying no rent.

The right trading-floor word is **desk**. A single firm operates a crypto-perps desk, an equity-stat-arb desk, etc. Desks share the firm's infrastructure and capital but have distinct research domains. That's exactly Kubera's structure.

**Recommendation:** Rename throughout.
- "Kubera Holding Company" → just "Kubera"
- "Flint firm" → "Flint desk"
- "QuantConnect firm" → "QC desk"
- `firm/flint/` stays (directory name OK because "firm" here reads as "the firm's working directory"; low confusion)
- Drop all "holding" language. CIO oversees *desks*, not *subsidiaries*.

---

## Finding 4 — Dama mapping is over-reverent

**Evidence:** `03-dama-mapping.md` maps Dama's 6+ team framework directly onto Kubera and treats "Most quantitative trading firms have converged on roughly the same basic organizational framework" as a normative target.

**Why this is wrong:** Dama describes firms with **30–100 humans**. Kubera has 1 human + Claude subagents. The governance and specialization pressures that force Dama's structure don't exist at this scale. Specifically:

- Dama's legal/compliance team exists because of SEC enforcement. Not relevant until live_real.
- Dama's dedicated data-engineering team exists because market-data parsers are 10k-LOC C++ codebases. Flint already provides this; Kubera doesn't have or need its own.
- Dama's infrastructure team exists because co-located servers, network cards, and exchange connectivity are real engineering problems. Kubera runs on a MacBook.
- Dama's separate researcher ≠ quant ≠ trader distinction reflects human skill specialization. A Claude agent prompted as a "researcher" can think at the "quant" level in the same session.

What IS useful from Dama and should be preserved:
- The research → core-dev → operations top-level split
- Production reconciliation as a **first-class concern**, not an afterthought
- Three sustainable strategy types (arbitrage, market taking, market making) as a taxonomy for research priorities
- Three signal categories (microstructure, model-based, rule-based)

**Recommendation:** Keep Dama as vocabulary and prioritization lens. Drop the direct role-to-role mapping — it's cargo-cult architecture.

---

## Finding 5 — Risk as an explicit agent is overengineering

**Evidence:** `02-org`, `06-ledger`, `04-pipeline` all treat `risk_flint` as a Claude subagent with its own role, prompt, and veto authority before every promotion.

**Why this is wrong:** Risk review for Kubera's scope is **deterministic**: concentration limits, correlation-to-book thresholds, per-market exposure caps, kill-condition triggers. Every one of these is a numeric comparison. No judgment needed. Wrapping a numeric comparison in a Claude session costs 10k+ tokens and adds latency for a decision that a `def evaluate_risk(strategy_id) -> (bool, str)` function would make in 10ms.

**Recommendation:** Risk becomes:
- `firm/flint/risk_policy.yaml` — the limits (human-edited, committed to git)
- `orchestrator/risk.py` — a policy-enforcement function called synchronously by auto-promoter
- When risk *vetoes* a promotion, that's a log line + ledger annotation. If the vetoing reasoning needs Claude judgment (rare, ambiguous case), the reviewer agent handles it on the next tick — not a separate role.

---

## Finding 6 — Reconciler and attributor should not be Claude agents

**Evidence:** `02-org`, `06-ledger`, `04-pipeline` specify `reconciler_flint` and `attributor_flint` as Claude roles that dispatch daily/weekly.

**Why this is wrong:** Reconciliation is **subtraction**. Attribution is **groupby-and-sum**. Neither requires language-model judgment. Both are pandas scripts. Running them as Claude sessions wastes ~35k tokens per run for work a `reconciler.py` file does for free and more reliably (pandas is deterministic; Claude output format isn't).

**Recommendation:**
- `orchestrator/reconciler.py` — daily cron, reads paper_fills + backtest equity, writes `reconciler_reports` rows, flags blockers. No prompt.
- `orchestrator/attributor.py` — weekly cron, groupby(researcher), writes `attribution_reports.csv` + a markdown summary file. No prompt.
- Ops (the agent) *reads* these reports and surfaces them in its journal. That's the only place a Claude agent is involved.

---

## Finding 7 — QSD vs QT split is cargo-culted

**Evidence:** `02-org` has separate `qsd_flint` (research judgment) and `qt_flint` (code review), with `qt_flint` marked "optional, can be merged into qsd". The doc itself admits the split is premature.

**Why this is wrong:** At a Dama-scale firm, QSD = PhD stat whiz, QT = ex-HFT C++ dev. They have genuinely different reading skills. At Kubera's scale, both are a Claude subagent reading markdown + Python. **Same model, same strengths.** Splitting them is paying a coordination tax for no specialization benefit.

**Recommendation:** Merge into a single **`reviewer`** role. One prompt. One session per review tick. Reviewer checks: hypothesis rigor, prelim reproducibility, code faithfulness, fee treatment, multi-testing honesty. Split *only* if empirical evidence shows the merged reviewer underperforms on either axis.

---

## Finding 8 — CIO as pure-human gate doesn't scale past N≈3 strategies

**Evidence:** `07-governance.md` hard-codes `live_pending_signoff → live_real` as CIO-only, with an 11-item checklist the operator must review per strategy.

**Why this is wrong:** For ≤3 live strategies, 11 manual checks is fine. For 10+ strategies (the eventual goal — live trading needs diversification), the CIO becomes the bottleneck. The architecture currently has **no relief valve**.

In practice experienced operators want a **standing policy**, not case-by-case review. "Auto-promote any strategy with live_simulated Sharpe > 1.5 AND correlation to book < 0.4 AND 60 days of reconciliation drift < 0.2" is a defensible policy. A per-instance click isn't higher-quality — it's just a ceremony.

**Recommendation:** Two live_real promotion modes:
1. **Case-by-case** — CIO clicks approve per strategy (current design). Default for the first 3 live strategies.
2. **Standing policy** — CIO writes rules to `firm/flint/live_real_policy.yaml`; the auto-promoter applies them. Any promotion under standing policy is still logged in the CIO dashboard for next-day review, with an optional "reverse this" button.

CIO opts into (2) when confidence warrants. This is consistent with how real trading desks delegate: within approved parameters, no ceremony.

---

## Finding 9 — No per-agent token budget

**Evidence:** `04-pipeline.md` mentions "watchdog auto-HALTs when token budget per day exceeded (currently 10M ceiling)". That's the only budget enforcement.

**Why this is wrong:** One runaway agent — a researcher caught in a 40-turn exploration loop — can burn 300k+ tokens in a single session. RUNBOOK §9 already has examples of this. A 10M/day firmwide ceiling gives no protection against one bad session; by the time the ceiling trips, the damage is done.

**Recommendation:** Add **per-role soft + hard caps** to the scheduler's dispatch:
- Soft cap: log warning at 80% of expected session tokens (e.g., researcher >40k in one session)
- Hard cap: kill the subprocess at 2× expected (e.g., researcher >100k in one session)
- Per-role daily rollup: researcher ≤500k/day, reviewer ≤200k/day, ops ≤100k/day, with separate alerts at each.

This is cheap — 20 lines of code in `orchestrator/scheduler.py` — and catches runaways early.

---

## Finding 10 — Strategy decay / demotion is not in the design

**Evidence:** `04-pipeline.md` shows clean forward progression `backtested → paper → live_simulated → live_pending → live_real`. "Paused" and "killed" are terminal stages, but there's no automated mechanism to demote a strategy when its Sharpe decays.

**Why this is wrong:** Strategy alpha decays. This is universally true. A live_real strategy with trailing-30-day Sharpe of 0.1 is dead weight — it's allocating capital away from other strategies with better expected returns. A silent-Sharpe-collapse that isn't caught until the weekly attribution report is two weeks of dead capital.

**Recommendation:** Add automated demotion:
- Daily check by ops: for each live_real strategy, compute trailing-30d realized Sharpe.
- If Sharpe < `decay_threshold` (default 0.3) for 3 consecutive days: auto-demote to `paused`.
- If trailing-7d drawdown > `strategy_kill_dd` (default 15%): auto-demote to `killed` AND close positions.
- CIO can override (re-promote) but the default action is protection.

Symmetric to auto-promotion: promotion rules and demotion rules in the same table, same enforcement pipeline.

---

## Finding 11 — 12-step migration is too long

**Evidence:** `08-migration.md` enumerates 12 steps over 6-8 weeks.

**Why this is wrong:** The *essential* change — researchers submit strategy.py directly, templates go away — is maybe 4 steps:
1. `submit_signal` accepts `strategy_py_content` and saves it; passes Flint's validator.
2. `real_run_tech` prefers the submitted strategy.py over template generation.
3. Rewrite researcher + reviewer prompts for direct-code workflow.
4. Delete the template classifier + renderers.

Platform-column, risk agent, new ledger tables, reconciler, attributor — none of these are prerequisites for the direct-code flip. Bundling them into "the migration" conflates the urgent (kill the template-mismatch class of bug) with the aspirational (full firm org).

**Recommendation:** Split into two phases.
- **Phase A (urgent, ~1 week):** Steps 1-4 above. Flint desk goes direct-code. Everything else unchanged.
- **Phase B (weeks-to-months, as the firm matures):** Collapse agent roles, add policy-driven risk, add reconciler/attributor as scripts, add decay handling, introduce the second desk when it's actually needed.

The original "Step 1: add platform column to 9 tables" is not in Phase A at all. It's arguably never needed if we use per-desk DBs.

---

## Finding 12 — Live-real checklist has unmeasurable items

**Evidence:** `07-governance.md` proposes an 11-item checklist including "researcher has attribution score > 0" and "reconciler drift < 0.3 Sharpe".

**Why this is wrong:** Neither `attribution_reports` nor `reconciler_reports` exist yet. A checklist that cites uncomputable metrics is theater; the CIO will approve anyway because the boxes can't be physically checked.

**Recommendation:** Scope the checklist to what's actually computable today:
- Days in paper ≥ N
- Paper Sharpe ≥ N
- Days in live_simulated ≥ N
- Live-sim Sharpe ≥ N
- Max drawdown in paper+sim ≤ firm policy
- Current live book's gross has room for this strategy

Once reconciler/attributor exist, add those items. No earlier.

---

## Finding 13 — flint serve + DuckDB coupling was patched, not fixed

**Evidence:** RUNBOOK §9.11 describes how `flint serve` holding a DuckDB write lock broke bridge backtests. The fix was a snapshot-copy of the DB file on every backtest. The proposed architecture doesn't address the underlying coupling.

**Why this matters:** Snapshot-copy is 16MB disk I/O per backtest (fine at Phase 3 cadence). But as the DB grows to 500MB+ (more markets, orderbook snapshots, tick-level data), snapshots become seconds of overhead per backtest. The real fix: decouple the data-read path from flint serve entirely.

**Recommendation:** The Flint desk's architecture doc should call out:
- **Data-read path:** the researcher's prelim_backtest + tech's backtest read via a read-only DuckDB connection against a snapshot file that's refreshed daily (not per backtest). Only ops refreshes snapshots.
- **Paper-trading path:** flint serve continues to own the live DB for paper sessions.
- **No reads of the live DB during backtests.** Ever.

This also addresses the "researcher and Tech read the same data" requirement naturally: both read from the daily snapshot, same bytes.

---

## Finding 14 — Promotion rules don't vary by strategy type

**Evidence:** `promotion_rules` table has one row per transition (`bt_to_paper`, `paper_to_livesim`, `livesim_to_pending`) per platform. All strategies on a platform use the same thresholds.

**Why this is wrong:** A market-making strategy and a weekly-rebalanced cross-sectional carry strategy have fundamentally different statistics. MM strategies have Sharpe 3+ but turn 1000× annually; XS carry has Sharpe 1.2 and turns 50×. A threshold that makes sense for one is wrong for the other.

**Recommendation:** Extend `promotion_rules` to optionally scope by strategy category (with a NULL category meaning "default rule for this platform"):
```sql
ALTER TABLE promotion_rules ADD COLUMN strategy_category TEXT;
-- Rules are matched with a falls-back-to-default lookup
```

Strategies declare their category in the artifact. Matching is `(platform, strategy_category)` with fallback to `(platform, NULL)`.

For Phase A, skip this. For Phase B, add it.

---

## Finding 15 — Strategy versioning is undefined

**Evidence:** Strategies are stored at `firm/strategies/<strat_id>/strategy.py` with no versioning. What if the researcher updates a strategy after paper results come in?

**Why this is wrong:** A mutable strategy file breaks every audit invariant. The ledger's `strategies.strategy_id` is a unique key tied to a specific backtest result; if the code changes, that result is meaningless.

**Recommendation:** Be explicit in the architecture that:
- A strategy is **immutable** once filed. Changes produce a new `strategy_id` that inherits the parent via `parent_strategy_id`.
- The researcher's workflow for "update a strategy" is: produce a new signal with `related_signals_tried` citing the original, submit a new strategy_py, start over.
- Git is optional but encouraged; each strategy dir is a natural commit.

---

## What to do with these findings

The audit recommends **editing the architecture plan**, not discarding it. Specifically:

1. **Merge and shorten the docs** from 10 files to 5. Drop "holding company" vocabulary. Use "desk".
2. **Collapse agents** to 4 types (researcher, reviewer, ops, cio).
3. **Defer the platform-column migration** until the second desk materializes. Use per-desk DBs when that happens.
4. **Move reconciler, attributor, risk out of the agent roster** and into deterministic Python modules.
5. **Add per-agent token budgets** to the scheduler.
6. **Add decay/demotion rules** symmetric with promotion rules.
7. **Split the migration** into Phase A (urgent, 4 steps, 1 week) and Phase B (gradual refinement).
8. **Right-size the live_real checklist** to computable items only.
9. **Decouple bridge reads from flint serve** fully (not just snapshot-per-backtest).

The edits land in the next file revisions. The original 10-file structure collapses to the following final set:

- `README.md` — index + overview (updated)
- `00-AUDIT.md` — this document (kept for history)
- `01-principles.md` — vision + invariants, tightened
- `02-structure.md` — agent roster (4 types) + desk model (replaces 02-org + 05-platform-firms)
- `03-pipeline.md` — stage machine + governance + handoffs (merges 04 + 07)
- `04-ledger.md` — schema + interfaces (trimmed 06, no platform column)
- `05-migration.md` — Phase A (4 steps) + Phase B outline (replaces 08)
- `06-open-questions.md` — kept, reduced

Old files (`03-dama-mapping.md`, `08-migration.md`, etc.) are consolidated or archived. The audit recommends the consolidation happen in a single commit to avoid confusing the doc state.
