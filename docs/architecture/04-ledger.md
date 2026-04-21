# 04 — Ledger and Interfaces

Schema, handoff contracts, and the CLI for the final architecture. Trimmed from the original 11k-line draft by dropping the `platform` column migration (per Finding 2).

## Schema philosophy

**One ledger file per desk.** `firm/flint/ledger.db` for the Flint desk. When a QC desk materializes: `firm/qc/ledger.db`. No `platform` column on any table. Cross-desk aggregation happens in the CIO dashboard, which unions across the databases.

The existing `firm/ledger.db` path will move to `firm/flint/ledger.db` during the reorganization step (migration step A-3). Everything under it keeps working.

## Schema changes vs. the current code

Minimal. Core table shape (agents, signals, strategies, rejections, transitions, sessions, positions, paper_fills, token_usage, promotion_rules) is unchanged. Three additions:

### 1. New columns on `signals` (direct-code support)

```sql
ALTER TABLE signals ADD COLUMN strategy_py_path TEXT;
ALTER TABLE signals ADD COLUMN prelim_backtest_path TEXT;
```

The researcher populates these at submission time. Reviewer and tech both read from them. Existing rows default to NULL, which marks "legacy template-path signal" and triggers the template fallback until Phase A step 4 is complete.

### 2. New columns on `strategies` (decay + review)

```sql
ALTER TABLE strategies ADD COLUMN code_quality_score INTEGER;    -- reviewer's 1-5
ALTER TABLE strategies ADD COLUMN risk_flag TEXT;                -- annotation from risk.py
ALTER TABLE strategies ADD COLUMN decay_state TEXT;              -- NULL | 'watching' | 'decayed'
ALTER TABLE strategies ADD COLUMN decay_entered_at TEXT;         -- for 3-day decay rule
```

### 3. New tables (only when their consumers are built)

These don't need to exist at Phase A. Add during Phase B when the corresponding script is written.

```sql
CREATE TABLE reconciler_reports (
    report_id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL REFERENCES strategies(strategy_id),
    observed_at TEXT NOT NULL,
    loop TEXT NOT NULL CHECK(loop IN ('paper_vs_backtest', 'live_vs_paper', 'fill_quality')),
    expected_sharpe REAL,
    observed_sharpe REAL,
    drift_sharpe REAL,
    drift_return_pct REAL,
    status TEXT NOT NULL CHECK(status IN ('within_tolerance', 'flagged', 'blocker')),
    reasoning TEXT
);
CREATE INDEX idx_reconciler_strategy ON reconciler_reports(strategy_id);

CREATE TABLE attribution_reports (
    attribution_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL CHECK(entity_type IN ('researcher', 'strategy')),
    entity_id TEXT NOT NULL,
    as_of TEXT NOT NULL,
    cumulative_pnl_usd REAL,
    strategies_promoted INTEGER,
    strategies_killed INTEGER,
    sharpe_live REAL,
    regime_breakdown_json TEXT,
    notes TEXT
);
CREATE INDEX idx_attribution_entity ON attribution_reports(entity_type, entity_id);

CREATE TABLE infra_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    observed_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('info', 'warn', 'error')),
    detail_json TEXT
);
```

### 4. Extending the rejection categories

```sql
-- Update the CHECK constraint for rejections.category to include:
--   'prelim_not_reproducible'
--   'implementation_diverges_from_hypothesis'
```

SQLite doesn't let you modify CHECK in place; this is a schema rewrite (rename + copy + drop). One of the steps in migration Phase A.

---

## Handoff contracts

Every role has a strict on-disk + in-ledger contract. Contract failures are loud (log + reject / retry); they are never silent.

### researcher → reviewer

**Contract (per signal):**
```
firm/flint/signals/<sig_id>/
├── signal.json             # hypothesis, stats, mechanism (schemas/signal.schema.json)
├── strategy.py             # passes flint.strategy.loader.validate_strategy_code
└── prelim_backtest.json    # output of bridge.run_backtest on strategy.py with firm's fee model
```

**Required:**
- `signal.json.signal_construction.strategy_py_path` points to the strategy.py
- `prelim_backtest.json.oos_sharpe` reconciles with `signal.json.preliminary_stats.out_of_sample_sharpe` within 0.3
- `prelim_backtest.json.fee_model` matches `firm/flint/fee_model.yaml`

**Failure mode:** reviewer rejects with `prelim_not_reproducible` and the researcher sees the diff in the next session's context.

### reviewer → tech

**Contract:** signal row with `status='approved'` and reviewer's transition row present. `strategy_py_path` on the signal must still point to a valid file.

**Failure mode:** tech re-validates the AST on the file; if validation fails (e.g., file was edited post-review), tech surfaces a `code_tampered` event and leaves status=`approved` for reviewer retry.

### tech → auto_promoter

**Contract:** `strategies` row with `stage='backtested'` and non-NULL `oos_sharpe`, `walk_forward_sharpe`.

### auto_promoter ↔ risk.py

Synchronous Python call, not a ledger handoff. `risk.evaluate_strategy_for_promotion(strategy_id, desk)` returns `(approved: bool, reason: str)`. Auto_promoter logs the reason in the transition row regardless.

### auto_promoter → ops

No explicit handoff; ops reads ledger. When a strategy enters paper or live_sim, ops picks it up on its next tick.

### ops → reconciler

Ops either:
- Runs `orchestrator.reconciler` functions directly in its tick, or
- Dispatches via a daily cron that writes rows independently.

The architecture is agnostic on which; the rows are what matters.

### reconciler → auto_promoter (feedback)

Auto_promoter reads the latest `reconciler_reports` for a strategy before promoting. A `status='blocker'` report blocks further promotion until the blocker is resolved.

---

## Agent prompt file structure

Every prompt lives under `.claude/agents/` with this header:

```markdown
---
name: <role>_<desk>                    # e.g. reviewer_flint
description: <one-sentence purpose>
---

# Role: <Role> on the <Desk> Desk

## Your job
<1-2 paragraphs — what you decide, not what you do procedurally>

## Your inputs
- Files you read: ...
- Ledger queries you run: ...
- Config you consult: ...

## Your outputs
- Ledger rows you write (tables + columns)
- Files you produce (specific paths)
- Stage transitions (if applicable)

## Quality bar
- <specific criteria>

## Budget + guardrails
- Per-session soft/hard token caps
- Per-day soft/hard daily caps
- Kill conditions — when to stop even if task incomplete

## What NOT to do
- <specific anti-patterns from past runs>
```

### Three new prompt files (Phase A / B)

- `.claude/agents/researcher_flint.md` — replaces current `researcher.md`. Emphasizes direct-code submission + prelim reproducibility.
- `.claude/agents/reviewer_flint.md` — new; reads code, checks for implementation faithfulness, rejects on new categories.
- `.claude/agents/ops_flint.md` — new; daily ops journal + kill-switch triggers + reconciliation summaries.

These supersede the current `researcher.md`, `qsd.md`, `tech.md`, `risk.md`, `qt.md` files. `tech.md` is deleted entirely (tech is Python now). `qsd.md` + `qt.md` merge into `reviewer_flint.md`. `risk.md` is deleted (risk is `risk.py`).

---

## `kub` CLI additions

Only what's needed. Current CLI stays; the following are additions.

```
# Desk management (replaces the imagined "firm list")
kub desk list
kub desk halt <desk>              # equivalent to touch firm/HALT_<desk>
kub desk resume <desk>            # equivalent to rm firm/HALT_<desk>
kub desk status <desk>            # agent rollcall, funnel, last ticks

# Strategy management
kub strategy list [--desk <d>] [--stage <s>]
kub strategy show <strat_id>      # prints backtest metrics + recent reconciler reports
kub strategy approve-live <strat_id> --cio <name>
kub strategy pause <strat_id> --reason <text>
kub strategy kill <strat_id> --reason <text>
kub strategy promote <strat_id> --stage <target>      # override; requires --cio

# Agent management
kub agent register <id> <role> --desk <desk> [--signal-quota N]
kub agent deactivate <id>
kub agent budget <id> --soft <tokens> --hard <tokens>

# Policy
kub policy set-live-real <desk> --from <yaml>         # standing live_real policy
kub policy show <desk>
```

No `--platform` flag on agent register; we use `--desk` for the same thing. One-word rename reflects the vocabulary shift.

---

## Observability (the CIO dashboard)

HTTP app at `orchestrator/dashboard.py`. Structure:

- **Overview** — all desks side-by-side. Per desk: funnel counts, tokens today, most recent session, last halt event.
- **Desk detail** — per desk: full funnel, strategy cards grouped by stage, recent rejections with reasons (last 24h), agent health.
- **Strategy detail** — backtest metrics, paper equity curve (if in paper), live equity curve (if live_real), recent reconciler reports, full transition history, the code (read-only view of strategy.py).
- **Promotion queue** — strategies in `live_pending_signoff`. Each card shows the computable checklist from §3 pipeline. Approve button enabled only when all boxes pass.
- **Risk** — aggregate exposures across desks, concentration metrics, correlation matrix of live_real strategies.
- **Audit** — last 100 transitions across all desks; all rejections in the last 7 days grouped by category.
- **Attribution** — researcher leaderboard (once `attributor.py` has ≥4 weeks of data), strategy leaderboard.

---

## Files referenced from this doc

A glossary of every file path mentioned in this architecture, for quick lookup:

| Path | Purpose |
|------|---------|
| `firm/flint/ledger.db` | The desk's authoritative ledger (SQLite) |
| `firm/flint/signals/<sig_id>/` | Per-signal artifact dir |
| `firm/flint/strategies/<strat_id>/` | Per-strategy immutable artifact dir |
| `firm/flint/research_agenda.md` | Theme priorities (human-edited) |
| `firm/flint/risk_policy.yaml` | Risk limits consumed by `risk.py` |
| `firm/flint/fee_model.yaml` | Canonical fee model (researcher must match) |
| `firm/flint/agent_budgets.yaml` | Per-agent token caps |
| `firm/flint/live_real_policy.yaml` | Optional standing policy for auto-live-promotion |
| `firm/flint/ops_journal.md` | Ops agent's daily log |
| `firm/flint/attribution/weekly_<date>.md` | Attributor's output |
| `firm/HALT` | Firmwide halt |
| `firm/HALT_flint` | Desk halt |
| `data/flint.duckdb` | Flint data store (live / write-lock held by flint serve) |
| `data/flint.duckdb.snapshot` | Daily read-only snapshot — what researchers + tech read from |
| `.claude/agents/researcher_flint.md` | Researcher prompt |
| `.claude/agents/reviewer_flint.md` | Reviewer prompt |
| `.claude/agents/ops_flint.md` | Ops prompt |
| `orchestrator/scheduler.py` | The tick loop |
| `orchestrator/ledger.py` | Schema + connection helpers |
| `orchestrator/risk.py` | Risk policy enforcement |
| `orchestrator/reconciler.py` | Drift detection |
| `orchestrator/attributor.py` | Weekly attribution |
| `orchestrator/auto_promoter.py` | Stage advancement (promotion + demotion) |
| `orchestrator/tech.py` | Mechanical strategy filer — not an agent |
| `orchestrator/bridge/flint.py` | Flint-specific run_backtest / start_paper / poll_fills |
| `orchestrator/bridge/qc.py` | QC-specific; doesn't exist yet |
| `scripts/phase*_watchdog.sh` | Watchdog |
