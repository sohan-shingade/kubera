# 02 — Structure: Desks and Roles

## The desk model

A **desk** is a full-stack trading team specialized to one platform. It has:

- **A platform binding** (Flint, or QC in the future). Strategies are written against that platform's API.
- **Its own data store** (`data/flint.duckdb`, or platform-equivalent).
- **Its own working directory** (`firm/flint/`).
- **Its own ledger** (`firm/flint/ledger.db`).
- **Its own research agenda, risk policy, promotion rules** (files under `firm/flint/`).
- **Its own agent roster.**

Kubera has **one desk today** (Flint). The structure is built for a second desk, but only when one is actually needed. In that case, the second desk is a copy-and-modify of the first, not a parameterization.

Shared across all desks (the "Kubera" layer, what the draft mistakenly called a "holding company"):

- The scheduler process (one Python `while True` loop that ticks all desks in turn)
- The CIO (one human)
- The CIO dashboard (one web app that unions views across desks)
- The kill-switch files (`firm/HALT` halts everything; `firm/HALT_<desk>` halts one desk)
- The Max-plan token budget (Claude subagents across desks share the daily limit)

---

## Agent roster (one desk)

Three agent types. Researcher is plural; the other two are singular.

```
┌───────────────────────────────────────────────────────┐
│  FLINT DESK                                           │
│                                                       │
│   ┌──────────────────┐                                │
│   │ researcher_flint │  — generates hypotheses +      │
│   │   _alice         │    Flint Strategy code         │
│   │ researcher_flint │                                │
│   │   _bob           │                                │
│   │ ... (2-3 total)  │                                │
│   └──────────┬───────┘                                │
│              │ submits: signal.json + strategy.py     │
│              │          + prelim_backtest.json        │
│              ▼                                        │
│   ┌──────────────────┐                                │
│   │ reviewer_flint   │  — reviews research rigor AND  │
│   │                  │    code faithfulness           │
│   └──────────┬───────┘                                │
│              │ approves/rejects                       │
│              ▼                                        │
│   ┌──────────────────┐                                │
│   │  (Python) tech   │  — mechanical: copy strategy,  │
│   │                  │    run_backtest, file results  │
│   └──────────┬───────┘                                │
│              │                                        │
│              ▼                                        │
│   ┌──────────────────┐                                │
│   │ ops_flint        │  — watches paper + live,       │
│   │                  │    runs drift/attribution      │
│   │                  │    scripts, alerts CIO         │
│   └──────────────────┘                                │
└───────────────────────────────────────────────────────┘
```

And outside the desk:

- **CIO** (human) — signs off on `live_real`, sets policy, owns kill switches
- **Scheduler** — dispatches the above every tick interval

---

## Role cards

Each role below gets: who they are, their inputs, their outputs, their token budget, what stops them.

---

### `researcher_<desk>_<name>` (plural, e.g. alice, bob)

**Who:** Claude subagents that originate alpha hypotheses for the desk's platform. Multiple instances allow rotation so no single researcher dominates the submission pool. Each has a `daily_signal_quota`.

**Produces** (per session, under `firm/<desk>/signals/<sig_id>/`):
- `signal.json` — hypothesis, mechanism, why-it-persists, preliminary stats (with variant count pre-registered, fees modeled), data requirements
- `strategy.py` — a Flint `Strategy` subclass. AST-validated by Flint's `validate_strategy_code` before acceptance.
- `prelim_backtest.json` — output of running `strategy.py` through `run_backtest` with the desk's canonical fee model. This is the reproducibility proof. Reviewer will re-run; delta must be < 0.3 Sharpe.

**Consumes:**
- `firm/<desk>/research_agenda.md` — theme priorities
- `firm/<desk>/ledger.db` — recent rejections (pattern-match what's been tried), recent approvals (don't resubmit dupes)
- `data/<desk>.duckdb` — read-only (via snapshot file, not the live DB) for hypothesis exploration and prelim backtest
- `.claude/agents/researcher_<desk>.md` — role prompt

**Token budget (soft/hard):** 50k / 100k per session. Most sessions under the new prompt come in under 40k.

**Runs when:** `signals WHERE status='under_review' COUNT(*) < 3`. Scheduler picks the researcher with fewest submissions today (rotation).

**Stops when:**
- Submission filed successfully, OR
- Hard token cap hit (subprocess killed), OR
- 3 consecutive orchestrator-validation rejections (researcher "rests" for a tick), OR
- `daily_signal_quota` exhausted for the day.

---

### `reviewer_<desk>` (singular, one per desk)

**Who:** The judgment gate. Reads submitted signal + strategy.py + prelim_backtest.json. Decides: approve, reject, or send-back-for-revision.

**Consumes (per batch):**
- All `signals WHERE status='under_review' AND desk=<this-desk>`
- Each signal's three artifacts
- `firm/<desk>/ledger.db` — similar-signal rejections (consistency check)
- `.claude/agents/reviewer_<desk>.md` — role prompt

**Produces:**
- `signals.status` → `approved` or `rejected`
- On rejection: `rejections` row with `category` + reasoning paragraph
- On approval: a transition row with approval note + `code_quality_score` (1-5)

**Rejection categories (extending current schema):**

| category | when to fire |
|----------|--------------|
| `insufficient_economic_hypothesis` | mechanism is vague / correlation-only |
| `multiple_testing_unadjusted_significant` | `related_signals_tried` × IS_sharpe fails Bonferroni |
| `overfitting_suspected` | IS-OOS gap > 1.0 Sharpe with no regime explanation |
| `insufficient_oos_gap` | `sample_period.end` < 90 days before today |
| `transaction_costs_kill_edge` | net-of-fees Sharpe < 0.5 |
| `prelim_not_reproducible` | re-running strategy.py differs from prelim_backtest by > 0.3 Sharpe |
| `implementation_diverges_from_hypothesis` | code doesn't implement the claimed mechanism |
| `duplicate_of_live` | correlation_to_existing_book > 0.7 against current live book |
| `other` | catch-all |

**Token budget:** 60k / 120k. Reading code + research in one pass is the expensive part.

**Runs when:** `signals WHERE status='under_review' COUNT(*) > 0 AND desk=<this-desk>`.

**Stops when:** queue drained.

---

### `ops_<desk>` (singular, one per desk)

**Who:** The live watcher. Monitors data health, paper-session health, live-strategy health, drift. Runs deterministic scripts and writes a human-readable journal.

**Consumes:**
- `strategies WHERE stage IN ('paper_trading', 'live_simulated', 'live_real')`
- `paper_fills` — latest fills per strategy
- `data/<desk>.duckdb` — staleness check
- Flint serve HTTP health endpoint
- Outputs from `orchestrator/reconciler.py` (run by this agent, or by cron)

**Produces:**
- `firm/<desk>/ops_journal.md` — daily human-readable log
- `infra_events` ledger rows for significant events (data stale, provider error, paper_serve_down)
- Alerts to the CIO dashboard
- Auto-demote actions (per decay rules; writes stage transitions)
- Kill-switch triggers (when thresholds breached)

**Token budget:** 30k / 60k per run. Ops is mostly reading outputs from scripts, writing journal entries.

**Runs when:** Every tick, after researcher/reviewer/tech have run.

**Stops when:** all live/paper strategies pass health checks; journal entry written.

**Distinction from deterministic scripts it drives:**
- `reconciler.py` does the arithmetic (paper vs backtest equity-curve comparison). Ops reads the output, annotates in journal.
- `attributor.py` runs weekly, produces `firm/<desk>/attribution_<week>.md`. Ops links it in the journal.
- `auto_promoter.py` runs inside the scheduler tick; advances strategies through stages. Ops sees the outcome in ledger transitions.

---

### `cio` (singular, human, shared across all desks)

**Who:** The operator. Not an agent. Owns the kill switches and the live_real gate.

**Consumes:**
- The CIO dashboard (aggregate across all desks)
- Ops journals
- Attribution reports

**Produces (by click or CLI command):**
- `live_pending_signoff → live_real` transitions (per strategy) — by default, case-by-case
- Optionally: a `firm/<desk>/live_real_policy.yaml` that lets the auto-promoter advance strategies under a standing rule. Every auto-promotion under policy still logs to the dashboard for review.
- Kill switches: `touch firm/HALT` or `touch firm/HALT_<desk>`
- Policy changes: risk limits, research agenda updates, promotion thresholds, agent quotas, agent hire/fire

**Decision cadence:**
- Daily: check dashboard (~15 min)
- Weekly: review attribution reports, decide any policy changes
- Per-event: respond to ops alerts (exceptions, not routine)

---

## Not-agents (deterministic Python modules)

These are in the doc explicitly because the original draft treated several of them as Claude roles, which was wrong.

### `orchestrator/risk.py`

A pure function library.

```python
def evaluate_strategy_for_promotion(strategy_id: str, desk: str) -> RiskDecision:
    """Return (approved: bool, reason: str). No I/O except reading ledger + policy."""
```

Reads `firm/<desk>/risk_policy.yaml` and the ledger. Checks: concentration, correlation-to-book, per-market exposure, firm gross cap, kill conditions. Returns a decision.

### `orchestrator/reconciler.py`

Two functions, both pandas-based.

```python
def compute_paper_vs_backtest_drift(strategy_id: str, desk: str) -> ReconReport: ...
def compute_live_vs_paper_drift(strategy_id: str, desk: str) -> ReconReport: ...
```

Runs daily via cron or ops dispatch. Writes `reconciler_reports` rows.

### `orchestrator/attributor.py`

Weekly script. Groupby-and-sum on closed trades.

```python
def run_weekly_attribution(desk: str) -> None:
    # Writes firm/<desk>/attribution_<week>.md and attribution_reports rows
```

### `orchestrator/auto_promoter.py`

Already not an agent in the current code; lives inside the scheduler tick. Adds the decay/demotion logic.

```python
def tick_promotions(desk: str) -> list[Transition]: ...
def tick_demotions(desk: str) -> list[Transition]: ...  # new: decay handling
```

### `orchestrator/bridge/`

The bridge is three functions per platform:
- `run_backtest(strategy_path, config) -> BacktestResult`
- `start_paper(strategy_path, config) -> session_id`
- `poll_paper_fills(session_id, since) -> list[Fill]`

No template classifier. No `generate_strategy_code`. Removed in migration Phase A.

---

## Cardinality (steady-state Flint desk)

| Role / module | Count | Notes |
|---------------|-------|-------|
| `researcher_flint_*` | 2-3 | More diversity = better rotation |
| `reviewer_flint` | 1 | Judgment should be consistent within the desk |
| `ops_flint` | 1 | One watcher is enough unless live book gets large |
| CIO | 1 | Shared across desks; is a human |
| `risk.py`, `reconciler.py`, `attributor.py`, `auto_promoter.py` | Python modules, not counted | |

That's **3 agent types + 1 human + 4 Python modules per desk.** Compare to the draft's 9-11 agent types. That's the win.

---

## What we explicitly do NOT have (and when to add it)

- **`feature_<desk>`** — a shared feature library. Add when ≥2 researchers duplicate the same feature computation. Signal is "I see the same rolling z-score code in 3 strategy.py files". Until then: each researcher computes its own features inside its strategy class.

- **`qt_<desk>`** (separate code reviewer) — add when `reviewer_<desk>`'s per-session token burn on code review exceeds 40% of its total. Before then: one reviewer handles both axes.

- **`live_executor_<desk>`** — a standalone Python service (not agent) that takes orders from the ledger and routes them to the desk's live broker API. Add when the desk's first strategy reaches `live_pending_signoff`. Until then: `bridge.deploy_live` raises `NotImplementedError` (current behavior).

- **Second desk** — see [`05-migration.md`](./05-migration.md) Phase B. Add when Flint has ≥3 proven live strategies AND the operator has capacity to monitor a second data stack.

- **Dedicated compliance role** — add when first desk goes live with real capital. Role is a human, not an agent. Responsibilities are jurisdiction-specific.

The pattern throughout: **add the role when evidence shows you need it, not because a framework says you should have it.**
