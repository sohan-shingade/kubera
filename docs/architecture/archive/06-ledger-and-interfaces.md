# 06 — Ledger Schema + Handoff Contracts

## Schema changes required for the migration

The current schema (`orchestrator/ledger.py::SCHEMA`) is single-platform. Every table that references agent work or strategy state needs a `platform` column and indexes on it.

### Additions to existing tables

```sql
-- agents
ALTER TABLE agents ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint';
CREATE INDEX idx_agents_platform_role ON agents(platform, role);

-- signals
ALTER TABLE signals ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint';
CREATE INDEX idx_signals_platform_status ON signals(platform, status);
-- Store the researcher's sanity-check path for qsd's prelim_not_reproducible check
ALTER TABLE signals ADD COLUMN prelim_backtest_path TEXT;
ALTER TABLE signals ADD COLUMN strategy_py_path TEXT;

-- strategies
ALTER TABLE strategies ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint';
CREATE INDEX idx_strategies_platform_stage ON strategies(platform, stage);
-- qt's code review score
ALTER TABLE strategies ADD COLUMN code_quality_score INTEGER;
-- risk_flint's veto flag
ALTER TABLE strategies ADD COLUMN risk_flag TEXT;

-- rejections
ALTER TABLE rejections ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint';

-- transitions
ALTER TABLE transitions ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint';

-- sessions
ALTER TABLE sessions ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint';
CREATE INDEX idx_sessions_platform ON sessions(platform);

-- promotion_rules
ALTER TABLE promotion_rules ADD COLUMN platform TEXT NOT NULL DEFAULT 'flint';
-- Existing seed rows become flint-scoped; new rows for other platforms can override
```

### New tables

```sql
-- Reconciler drift observations (Loop A, B, C from 04-pipeline.md)
CREATE TABLE reconciler_reports (
    report_id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL REFERENCES strategies(strategy_id),
    platform TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    loop TEXT NOT NULL CHECK(loop IN ('paper_vs_backtest', 'live_vs_paper', 'live_vs_expected_capacity')),
    expected_sharpe REAL,
    observed_sharpe REAL,
    drift_sharpe REAL,
    drift_return_pct REAL,
    status TEXT NOT NULL CHECK(status IN ('within_tolerance', 'flagged', 'blocker')),
    reasoning TEXT
);
CREATE INDEX idx_reconciler_strategy ON reconciler_reports(strategy_id);

-- Attribution (weekly, per researcher / per strategy)
CREATE TABLE attribution_reports (
    attribution_id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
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
CREATE INDEX idx_attribution_entity ON attribution_reports(entity_type, entity_id, platform);

-- Infra health snapshots
CREATE TABLE infra_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK(event_type IN (
        'data_stale', 'provider_error', 'paper_serve_down', 'paper_serve_up',
        'store_bloat', 'backfill_complete', 'backfill_failed'
    )),
    severity TEXT NOT NULL CHECK(severity IN ('info', 'warn', 'error')),
    detail_json TEXT
);
CREATE INDEX idx_infra_events_platform_time ON infra_events(platform, observed_at);
```

### Ops journal (append-only log of human-readable operational events)

Kept as a text file `firm/<platform>/ops_journal.md`, not a table. Reasoning: humans read it; SQL would make it worse.

---

## Handoff contracts between roles

Every role has an **input contract** (what it expects to find on-disk / in-ledger) and an **output contract** (what it produces). Handoffs fail loudly (not silently) when the contract isn't met.

### researcher → qsd handoff

**Input to qsd (per signal):**
```
firm/signals/<sig_id>/
├── signal.json             # hypothesis, stats, mechanism — shape per schemas/signal.schema.json
├── strategy.py             # Flint Strategy subclass; passes validate_strategy_code
└── prelim_backtest.json    # output of run_backtest(strategy.py, <config in signal_construction>)
```

**Contract requirements:**
- `signal.json.signal_construction.strategy_py_path` must point to a valid file
- `prelim_backtest.json.oos_sharpe` must match `signal.json.preliminary_stats.out_of_sample_sharpe` within 0.3
- `prelim_backtest.json.fee_model` must match the firm's canonical fee model (5bp taker default)

**Failure:** qsd rejects with `prelim_not_reproducible` and the researcher sees the diff in the next session's context.

### qsd → tech handoff

**Input to tech (per approved signal):**
- All of above, plus
- `signals.status = 'approved'`
- Transition row confirming qsd approval

**Contract requirements:**
- Tech MUST use the `strategy.py` file referenced by the signal, unmodified
- Tech's backtest config MUST use the same fee_model as the prelim

**Output from tech:**
```
firm/strategies/<strat_id>/
├── strategy.py           # immutable copy of the signal's strategy.py
├── config.json           # the exact backtest config used
└── raw/
    └── backtest_<ts>.json  # full Flint BacktestResult payload
```

And the `strategies` ledger row.

### tech → auto-promoter handoff

**Input:** any `strategies WHERE stage='backtested'` with metrics populated.

**Contract requirements:**
- `strategies.oos_sharpe` is non-NULL
- `strategies.walk_forward_sharpe` is non-NULL (real or proxy)

**Output:** stage transition OR annotation noting why promotion was gated.

### auto-promoter → risk_flint handoff

**Before advancing stage,** auto-promoter asks risk for approval:
1. auto-promoter writes a `risk_request` (in-memory or a row in a new `risk_requests` table)
2. risk_flint reads, evaluates, writes an answer
3. auto-promoter reads answer, advances stage or annotates veto

In practice, risk_flint can be synchronous (just a function call in scheduler) in phase 3 — upgrade to async if risk logic grows complex.

### auto-promoter → ops_flint handoff

When a strategy enters paper_trading or live_simulated:
- auto-promoter writes a `strategy.py` reference + `venue_paper_id` + expected_sharpe
- ops_flint picks up on next tick and starts monitoring

No explicit contract beyond the ledger rows.

### ops_flint → reconciler handoff

ops_flint polls fills via bridge; reconciler_flint reads `paper_fills` + strategy's backtested equity curve and computes drift. The only contract: fills must be in the ledger by the time reconciler runs.

### reconciler → auto-promoter feedback

`reconciler_reports.status='blocker'` blocks further promotion of that strategy.

### attributor → researcher feedback

Weekly `attribution_reports` row per researcher → researcher sees their score in the next session's context (read from ledger). This is how researchers learn which themes are working.

---

## Agent prompt contracts (per role)

Each agent's `.claude/agents/<role>_<platform>.md` file has a standard structure. The prompts differ by role but the shape is identical.

```markdown
---
name: <role>_<platform>
description: <one-line purpose>
---

# Role: <Role> on <Platform>

## Your job
<1-2 paragraphs — what you decide, not what you do procedurally>

## Your inputs (where to look)
- Files: ...
- Ledger queries: ...
- Config: ...

## Your outputs (what you produce)
- Ledger writes (specific tables + columns)
- Files (specific paths)
- Stage transitions (if applicable)

## Quality bar / rejection reasons
- <specific criteria>
- <more specific criteria>

## Budget + guardrails
- Max turns: N
- Token budget (soft): X
- Kill conditions: <when to stop, even if task incomplete>

## What NOT to do
- <specific anti-patterns>
```

### researcher_flint prompt (sketch)

Key differences from the current `researcher.md`:
- **Platform scope:** All examples use Flint APIs. No generalist "you could use QuantConnect" language.
- **Direct-code mandate:** Step 5 is "write the Strategy class", not "write a formula". Steps show the exact class skeleton.
- **Reproducibility mandate:** Step 5.5 (new) is "dry-run the class through run_backtest and save prelim_backtest.json". Submission is rejected without this artifact.
- **Theme rotation:** Explicit query on recent rejections + recent submissions. No funding-carry variant if last 3 signals were funding carry.

### qsd_flint prompt (sketch)

- Reads `strategy.py` as CODE, not pseudocode. Checks entry rule, exit rule, param sanity.
- Checks `prelim_backtest.json` reproducibility gate (re-run should be within 0.3 Sharpe)
- Applies multiple-testing adjustment using `prior_art_check.related_signals_tried`
- Rejection template is a markdown block with category + reasoning + suggestion

### tech_flint prompt (sketch)

Tech can be almost non-interactive. The scheduler can call it as a Python function rather than spinning up a claude session. Token budget: near zero for this role. It's mostly mechanical: AST validate, call run_backtest, file artifacts, emit events.

If tech stays as a claude session (for observability / narrative), the prompt is:
> Review this approved signal. Copy strategy.py to firm/strategies/<strat_id>/, run the bridge backtest, insert the strategies row. If backtest fails, file a detailed error.

### risk_flint prompt (sketch)

Reads `firm/flint/risk_policy.yaml`, computes metrics against current live book, returns approve/veto with reasoning.

### ops_flint prompt (sketch)

Reads `strategies WHERE stage IN (paper_trading, live_simulated, live_real) AND platform='flint'`. For each: poll fills, compare to expected equity, flag drift > threshold. Write `ops_journal.md` entry. If any strategy breaches kill conditions, write `firm/HALT_flint` or demote the specific strategy via ledger update.

### reconciler_flint prompt (sketch)

Runs daily. For each paper/live strategy: compute drift_sharpe and drift_return. Write `reconciler_reports` rows. If drift exceeds blocker threshold, annotate the strategy with a risk_flag.

### attributor_flint prompt (sketch)

Runs weekly. Computes per-researcher cumulative PnL, per-strategy regime breakdown. Writes `attribution_reports` rows + a human-readable summary in `firm/flint/attribution/weekly_<date>.md`.

---

## The `kub` CLI — new flags

Current CLI:
```
kub init
kub agent register <id> <role> [--signal-quota N]
```

New:
```
kub init [--platform <name>]           # initializes only that platform's firm scaffolding
kub agent register <id> <role> --platform <name> [--signal-quota N]
kub strategy list [--platform <name>] [--stage <stage>]
kub strategy approve-live <strat_id> --cio <name>     # human signoff gate
kub strategy pause <strat_id> --reason <text>
kub firm list                           # show all firms
kub firm halt <platform>                # creates firm/HALT_<platform>
kub firm resume <platform>              # removes firm/HALT_<platform>
kub firm status <platform>              # agent rollcall, current funnel, last ticks
```

---

## Observability: what's visible in the CIO dashboard

The `orchestrator.dashboard` HTTP app, platform-scoped:

- **Overview tab:** all firms side-by-side (funnel, last session, tokens today)
- **Per-firm tab:** full funnel, strategy cards, recent rejections with reasons, agent health
- **Per-strategy tab:** backtest metrics, paper equity curve (if in paper), drift reports, code
- **Promotion queue:** strategies in `live_pending_signoff` awaiting human click
- **Risk tab:** aggregate exposures across firms, concentration metrics, correlation matrix
- **Audit tab:** last 100 transitions; all rejections by category
- **Attribution tab:** researcher leaderboard, strategy leaderboard
