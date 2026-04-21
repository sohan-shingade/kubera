# 03 — Pipeline: Idea to Live Capital

One diagram, per-stage specs, handoff contracts, kill switches, and the human-in-the-loop. Merged from what the original draft split across `04-pipeline.md` and `07-governance.md`.

## Stage machine

```
  (no artifact yet)
        │
        │  researcher submits (signal.json + strategy.py + prelim_backtest.json)
        ▼
  ┌──────────────┐
  │  submitted   │  orchestrator validator: schema + OOS gap + strategy.py AST
  └──────┬───────┘
         │ pass: → under_review;  fail: → rejected (category='structural_*')
         ▼
  ┌──────────────┐
  │ under_review │  REVIEWER: research rigor + code faithfulness + prelim-reproducibility
  └──────┬───────┘
         │ approve: → approved; reject: → rejected (8 categories)
         ▼
  ┌──────────────┐
  │   approved   │  (Python) tech: copy strategy.py → strategies/; run_backtest; file metrics
  └──────┬───────┘
         │
         ▼
  ┌──────────────┐
  │  backtested  │  auto_promoter + risk.py check promotion gate
  └──────┬───────┘
         │ oos_sharpe ≥ min AND walk_forward ≥ min AND corr ≤ max AND risk.approved
         ▼
  ┌───────────────────┐
  │  paper_trading    │  flint serve runs paper session; ops watches
  └──────┬────────────┘
         │ days ≥ 14 AND paper_sharpe ≥ 0.8 AND drift within tolerance AND risk.approved
         ▼
  ┌──────────────────┐
  │  live_simulated  │  (same as paper; tighter reconciler cadence)
  └──────┬───────────┘
         │ days ≥ 30 AND sharpe ≥ 1.0 AND risk.approved
         ▼
  ┌──────────────────────┐
  │ live_pending_signoff │  surfaces on CIO dashboard
  └──────┬───────────────┘
         │ 🧑 CIO approves (or standing policy auto-approves)
         ▼
  ┌──────────────┐
  │  live_real   │  real capital via live_executor_<desk>; ops + reconciler continue
  └──────┬───────┘
         │ decay: trailing-30d sharpe < 0.3 for 3 days → paused
         │ disaster: trailing-7d drawdown > 15% → killed (positions closed)
         ▼
  ┌─────────────────┐
  │ paused / killed │  terminal (or operator re-promotes paused)
  └─────────────────┘
```

---

## Stage-by-stage spec

Each stage shows: **who acts**, **input contract** (what must exist on disk / in ledger), **output contract**, **stop condition**.

### 1. → `submitted`

- **Who:** `researcher_<desk>_<name>`.
- **Input:** none.
- **Output:** new row in `signals` with three artifact paths populated, status=`submitted`.
- **Stop:** submission filed, or token hard-cap hit, or 3 consecutive structural rejections.

### 2. `submitted` → `under_review` (or `rejected` structurally)

- **Who:** synchronous validator in `orchestrator/validators.py`.
- **Input contract:** signal.json matches schema; strategy.py passes Flint AST validator; prelim_backtest.json exists.
- **Output contract:** stage flips; transition row.
- **Stop:** validator returns.

### 3. `under_review` → `approved` or `rejected`

- **Who:** `reviewer_<desk>`.
- **Input contract:** for each under_review signal, all three artifacts plus the ledger.
- **Output contract:**
  - On approve: `signals.status=approved`, transition row with `code_quality_score` (1-5) and reviewer's note.
  - On reject: `rejections` row with category (8 options) + reasoning; signal → rejected. Researcher sees this context in their next session.
  - On revise (new third option): signal stays `under_review` with a reviewer note in transitions; researcher is expected to read + resubmit.
- **Stop:** queue drained.

### 4. `approved` → `backtested`

- **Who:** `tech` — a ~30-line function in `orchestrator/tech.py`. Not an agent.
- **Input contract:** approved signal with strategy.py path populated.
- **Output contract:**
  - Copy `signals/<sig_id>/strategy.py` → `strategies/<strat_id>/strategy.py` (immutable artifact; never edited after).
  - Call `bridge.run_backtest(strategy.py, config)` on OOS window (post-`sample_period.end` through today).
  - Compute walk_forward_sharpe — real if strategy defines `parameters()`, proxy `oos × 0.5` otherwise (see RUNBOOK §9.7).
  - Insert `strategies` row.
  - Update parent signal → `in_implementation`.
- **Stop:** one row per approved signal.

### 5. `backtested` → `paper_trading`

- **Who:** `auto_promoter.tick_promotions()` (inside scheduler) + `risk.evaluate_strategy_for_promotion()`.
- **Gate (read from `promotion_rules WHERE rule_id='bt_to_paper'`):**
  - `oos_sharpe ≥ min_oos_sharpe` (default 0.8)
  - `walk_forward_sharpe ≥ min_walk_forward_sharpe` (default 0.6)
  - `correlation_to_book ≤ max_correlation_to_book` (default 0.7)
  - `risk.evaluate(...) → (True, _)` — deterministic policy check
- **On pass:** `bridge.start_paper(strategy.py, config)` → session_id, update `venue_paper_id` + stage + stage_entered_at. Transition row.
- **On risk veto:** strategy stays at `backtested` with `risk_flag` annotation. Re-evaluated next tick once the blocking condition changes.

### 6. `paper_trading` → `live_simulated`

- **Who:** `auto_promoter` + `risk` + `reconciler`.
- **Gate:**
  - `paper_days_completed ≥ 14` (default; tunable)
  - `paper_sharpe ≥ 0.8`
  - `|paper_sharpe - backtested_oos_sharpe| ≤ 0.5` (drift-within-tolerance, from reconciler_reports)
  - `risk.evaluate(...) → True`
- **What changes:** ledger stage only. The Flint paper session keeps running. `ops` switches this strategy into tighter monitoring cadence.

### 7. `live_simulated` → `live_pending_signoff`

- **Who:** `auto_promoter`.
- **Gate:**
  - `live_simulated_days ≥ 30`
  - `live_simulated_sharpe ≥ 1.0`
  - risk still approves
- **What changes:** stage flips; strategy surfaces on CIO dashboard awaiting click.

### 8. `live_pending_signoff` → `live_real`

- **Who:** **CIO (human)** or **standing policy** in `firm/<desk>/live_real_policy.yaml`.
- **Case-by-case path (default):**
  - CIO opens the strategy's dashboard card
  - Reviews the computable checklist (see below)
  - Clicks approve, or uses CLI `kub strategy approve-live <strat_id> --cio <name>`
- **Standing-policy path (optional):**
  - If `firm/<desk>/live_real_policy.yaml` defines rules and the strategy satisfies them, auto_promoter advances the strategy.
  - Every auto-promotion still logs to the dashboard with "auto-promoted under policy: <rule-id>" for next-day review.
- **What changes:**
  - `strategies.human_signed_off_by` and `human_signed_off_at` populated (for case-by-case; for policy path, CIO name = "standing_policy:<rule-id>").
  - `live_executor_<desk>` (the broker-facing service, separate from agents) picks up order flow.
  - Reconciler switches to live-vs-paper loop (compares broker fills to shadow paper fills daily).

**Live-real readiness checklist (computable items only):**

- [ ] `paper_days_completed ≥ 30`
- [ ] `paper_sharpe ≥ 0.8`
- [ ] `live_simulated_days ≥ 30`
- [ ] `live_simulated_sharpe ≥ 1.0`
- [ ] `|live_sim_sharpe - paper_sharpe| ≤ 0.3` (reconciler drift passes)
- [ ] Max drawdown (paper + live_sim combined) ≤ firm policy cap
- [ ] `correlation_to_live_book ≤ 0.7`
- [ ] Firm gross exposure has room for this strategy's planned size
- [ ] `risk.evaluate(...) → True`
- [ ] `code_quality_score ≥ 3 / 5` from reviewer

These are all numeric. The dashboard computes each live; the approve button is disabled unless all pass. Items like "researcher attribution score" from the original draft are dropped — they can be added once `attributor.py` is running for ≥4 weeks.

### 9. `live_real` → `paused` or `killed` (the decay / disaster branch)

- **Who:** `ops` (daily checks) + `auto_promoter.tick_demotions()`.
- **Decay rule (default; per-desk tunable):**
  - Trailing 30-day live realized Sharpe < 0.3 for 3 consecutive days → auto-demote to `paused`. Positions stay open; strategy stops taking new trades.
  - Operator can re-promote `paused` → `live_real` with an explicit CLI action.
- **Disaster rule:**
  - Trailing 7-day drawdown > 15% → auto-demote to `killed`. `live_executor_<desk>` closes all positions. Terminal state.
  - CIO can force earlier kill at any time.

---

## Reconciliation loops (Dama's "production reconciliation" discipline)

Three loops, all in `orchestrator/reconciler.py`. Pure pandas, no Claude.

### Loop A — paper vs backtest (runs daily per paper/live_sim strategy)

```
expected = strategy.backtest_result.equity_curve
actual   = derive_equity_curve_from_paper_fills(...)
drift_sharpe = sharpe(actual) - sharpe(expected)
drift_return_pct = cum_return(actual) - cum_return(expected)

if |drift_sharpe| > 0.5 or |drift_return_pct| > 10%:
    write reconciler_reports row with status='flagged'
    annotate strategy with risk_flag until explained
```

### Loop B — live vs paper (runs daily per live_real strategy)

`live_equity` (from broker) vs `paper_equity` (shadow session still running alongside live):

```
if |live - paper| / |paper| > 5%: status='flagged'
if > 10%: status='blocker', auto-pause the strategy
```

### Loop C — fill-quality drift (per-trade, per venue)

```
if fill_slippage > 2× model_slippage:
    increment strategy's slippage_flag_count
    if count ≥ 5 in 7 days: demote strategy to paused
```

All three loops write to `reconciler_reports`. Ops reads the latest reports, summarizes in the daily journal, and surfaces blockers to the CIO dashboard.

---

## Kill switches

Six levels, lowest to highest blast radius:

1. **Per-strategy pause.** Any agent or the CIO can set `strategies.stage='paused'`. Stops promotion and new trades. Positions stay open (safer than force-closing).
2. **Per-strategy kill.** Sets stage=`killed`. `live_executor` closes positions. Used for disaster conditions.
3. **Desk-level halt.** `touch firm/HALT_<desk>`. Scheduler skips that desk's ticks. Live strategies continue running; no new research, promotion, or reconciliation. Reverse: `rm firm/HALT_<desk>`.
4. **Global halt.** `touch firm/HALT`. All desks pause. Same semantics but wider.
5. **Watchdog auto-halt.** Background script (`scripts/phase<N>_watchdog.sh` or its successor) auto-halts on: daily token cap exceeded, traceback in scheduler log, scheduler unresponsive > 30 min, disk space low. Writes HALT + status file.
6. **Broker-level kill.** Human goes direct to the broker (Hyperliquid web, IB client) and closes manually. Ultimate fallback. Kubera must never API-lock the operator out of direct access.

---

## What counts as "automated" vs "human"

| Decision | Who |
|---|---|
| Is this hypothesis worth reviewing? | validator (code) |
| Is this hypothesis defensible? | reviewer (agent) |
| Does the code implement the hypothesis? | reviewer (same agent) |
| Do the backtest metrics clear promotion threshold? | auto_promoter + risk (code) |
| Does paper performance clear live_sim threshold? | same |
| Does live_sim performance clear pending threshold? | same |
| **Does this strategy take real capital?** | **CIO (default) or standing policy (opt-in)** |
| Has this strategy decayed? Pause it. | auto_promoter.tick_demotions (code) |
| Has this strategy disasterized? Kill it. | same, using drawdown rule |
| Should the whole firm halt? | CIO, or watchdog if trip condition |

The only decision that is pure-human-by-default is `live_pending_signoff → live_real`. Everything else is code-driven, including decay/demotion (which the original draft omitted).

---

## Per-agent token budget (the bound the original draft missed)

Scheduler enforces caps at dispatch:

| Role | Per-session soft / hard | Per-day soft / hard |
|------|------------------------|---------------------|
| researcher | 50k / 100k | 500k / 1M |
| reviewer | 60k / 120k | 300k / 600k |
| ops | 30k / 60k | 150k / 300k |
| Desk total | — | 1M / 2M |
| All desks | — | 5M / 10M (Max-plan headroom) |

- **Soft cap:** log warning; continue. Gives an early signal a prompt has drifted wordy.
- **Hard cap:** kill subprocess. Protects against runaway exploration loops (RUNBOOK §9 precedent).

Caps live in `firm/<desk>/agent_budgets.yaml`. CIO-editable.

---

## Audit trail

Everything material lands in the ledger. Non-negotiable rows for live_real actions:

- `transitions` row with actor, timestamp, reasoning
- `strategies.human_signed_off_by` + `human_signed_off_at` populated
- On demotion / kill: reason text in the transition's `reasoning` column
- On manual broker-side intervention: `ops_journal.md` entry dated and signed by CIO

Standard prop-desk discipline, enforced by convention; reviewed by the CIO in weekly policy review.
