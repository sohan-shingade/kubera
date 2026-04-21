# 04 — The Research-to-Live Pipeline

## Stage machine (end-to-end, Flint firm)

```
  ┌──────────────┐
  │ NO ARTIFACT  │ researcher sessions run autonomously when queue is thin
  └──────┬───────┘
         │ researcher submits signal.json + strategy.py + prelim_backtest.json
         ▼
  ┌──────────────┐
  │  submitted   │  orchestrator validator: schema, OOS gap, sources
  └──────┬───────┘
         │ pass structural → to under_review; fail → rejected
         ▼
  ┌──────────────┐
  │ under_review │  qsd_flint reviews hypothesis + prelim + strategy.py
  └──────┬───────┘
         │ approve → approved; reject → rejected (6 categories); revise → back to researcher
         ▼
  ┌──────────────┐
  │   approved   │  qt_flint optional code review (or merged into qsd)
  └──────┬───────┘
         │ code OK
         ▼
  ┌──────────────┐
  │     [Tech]   │  tech_flint runs backtest via bridge.run_backtest
  └──────┬───────┘
         │ backtest complete; strategy row inserted
         ▼
  ┌──────────────┐
  │  backtested  │  auto-promoter + risk_flint evaluate promotion gate
  └──────┬───────┘
         │ oos_sharpe ≥ bt_to_paper.min_oos_sharpe AND risk approved
         ▼
  ┌───────────────────┐
  │  paper_trading    │  flint serve runs the paper session; ops_flint monitors
  └──────┬────────────┘
         │ paper_days ≥ threshold AND paper_sharpe ≥ threshold AND risk approved
         ▼
  ┌──────────────────┐
  │  live_simulated  │  (same as paper, but tighter monitoring — catches paper→live drift early)
  └──────┬───────────┘
         │ live_simulated_days ≥ threshold AND sharpe ≥ threshold AND risk approved
         ▼
  ┌──────────────────────┐
  │  live_pending_signoff │  CIO sees it on the dashboard
  └──────┬───────────────┘
         │ 🧑 HUMAN SIGNOFF
         ▼
  ┌──────────────┐
  │  live_real   │  real capital. ops_flint watches; reconciler_flint reports drift
  └──────┬───────┘
         │ at any time: kill condition → paused or killed
         ▼
  ┌──────────────┐
  │ paused/killed│
  └──────────────┘
```

## Per-stage specification

### Stage 1: No artifact → `submitted`

**Who acts:** `researcher_flint_*`

**What happens:**
1. Scheduler's tick fires `research_needed = (under_review_count < 3 AND platform='flint')`
2. Scheduler picks the researcher with fewest submissions today (rotation)
3. Scheduler dispatches a claude subagent with prompt:
   - Theme from `firm/research_agenda.md`, rotated away from last 5 themes
   - Rejection history context (what's been rejected and why)
   - Reproducibility mandate: prelim_backtest.json must match what Tech would get
4. Subagent: reads agenda, picks theme, writes hypothesis → formula → Strategy class → prelim_backtest, submits via `kub` CLI

**What's produced in `firm/signals/<sig_id>/`:**
- `signal.json` — hypothesis, mechanism, prelim_stats (with variant count + fees modeled)
- `strategy.py` — the Flint Strategy class (AST-validated)
- `prelim_backtest.json` — output of `run_backtest(strategy.py, config)` with the firm's fee model

**Ledger rows:**
- `signals` — one row, `status='submitted'`, `platform='flint'`
- `sessions` — one row, `role='researcher_flint'`, `tokens_used`, `notes`

**Stops:** subagent completes or hits `max_turns=40` without submission → budget waste, session recorded as exit=1.

---

### Stage 2: `submitted` → `under_review` (or `rejected` structurally)

**Who acts:** orchestrator validator (synchronous code in `orchestrator/validators.py`)

**What happens:** Structural-only checks. No judgment.
- `signal.json` matches `schemas/signal.schema.json`
- `sample_period.end ≤ today - 90 days` (OOS gap)
- `asset_class ∈ {crypto_perps, solana_perps}` for Flint firm — other asset_class rejects with `platform_mismatch`
- `strategy.py` exists and passes `flint.strategy.loader.validate_strategy_code`
- `prelim_backtest.json` exists and includes oos_sharpe
- `data_requirements.sources` names at least one provider

**What's produced:**
- `signals.status` → `under_review` (pass) or `rejected` (fail with `category='structural_*'`)
- `transitions` row

**Stops:** validator returns.

---

### Stage 3: `under_review` → `approved` or `rejected`

**Who acts:** `qsd_flint`

**What happens:**
1. Scheduler's tick sees `under_review_count > 0 AND platform='flint'`
2. Dispatches qsd_flint subagent with prompt: review every under_review signal in the queue
3. QSD reads signal.json + strategy.py + prelim_backtest.json for each
4. QSD decides: approve, reject (with category + reasoning), or revise (send back)

**New rejection categories beyond what already exists:**
- `prelim_not_reproducible` — re-run strategy.py with prelim's config; if |oos_sharpe - prelim.oos_sharpe| > 0.3, fail. This enforces Principle 1 (intent = implementation).
- `implementation_diverges_from_hypothesis` — strategy.py doesn't implement the claimed mechanic

**What's produced:**
- `signals.status` update
- `rejections` row (if rejected)
- `transitions` row
- `sessions` row for the QSD session

---

### Stage 4: `approved` → `backtested`

**Who acts:** `tech_flint`

**What happens (much simpler now):**
1. For each approved signal:
   - Copy `strategy.py` to `firm/strategies/<strat_id>/strategy.py` (immutable artifact)
   - Call `flint_bridge.run_backtest(strategy.py, config)` on the firm's OOS window (post sample_period.end through today)
   - Compute walk_forward_sharpe (real if strategy defines `parameters()`, proxy = oos × 0.5 otherwise)
   - Insert `strategies` row with stage=`backtested` and full metrics
   - Update parent signal to `in_implementation`

**What tech does NOT do:**
- No template classification
- No code generation
- No implementation decisions

**Ledger rows:**
- `strategies` — one row
- `signals` update
- `transitions`
- `sessions`

---

### Stage 5: `backtested` → `paper_trading`

**Who acts:** `auto-promoter` (scheduler code) + `risk_flint` review

**Gate conditions (from `promotion_rules WHERE rule_id='bt_to_paper' AND platform='flint'`):**
- `oos_sharpe ≥ min_oos_sharpe` (default 0.8)
- `walk_forward_sharpe ≥ min_walk_forward_sharpe` (default 0.6)
- `correlation_to_book ≤ max_correlation_to_book` (default 0.7)
- `risk_flint.approved = true` (veto power)

**What happens on pass:**
1. Bridge calls `start_paper(strategy.py, paper_config)` → Flint serve session_id
2. `strategies.venue_paper_id` set, `stage` advances, `stage_entered_at` = now
3. `transitions` row

**On risk_flint veto:**
- Strategy stays at `backtested` with a `risk_flag` annotation
- Doesn't re-promote until risk flag cleared

---

### Stage 6: `paper_trading` → `live_simulated`

**Who acts:** `auto-promoter` + `ops_flint` observations + `risk_flint`

**Gate conditions (from `paper_to_livesim`):**
- `paper_days_completed ≥ min_paper_days` (default 14)
- `paper_sharpe ≥ min_paper_sharpe` (default 0.8)
- `|paper_sharpe - backtested_oos_sharpe| ≤ max_live_paper_sharpe_gap` (default 0.5)
- `risk_flint.approved`
- `reconciler_flint` has reported drift within tolerance

**What happens:** Promotion is just a ledger-stage change. The Flint paper session continues. `live_simulated` differs from `paper_trading` in that **monitoring granularity is tighter** — `ops_flint` polls more frequently and `reconciler_flint` runs daily instead of weekly.

---

### Stage 7: `live_simulated` → `live_pending_signoff`

**Who acts:** `auto-promoter`

**Gate:**
- `live_simulated_days ≥ 30`
- `live_simulated_sharpe ≥ 1.0` (note: higher bar than paper)
- All risk gates passed

**What happens:** Strategy surfaces on the CIO dashboard with full artifact + attribution history. Now awaiting human click.

---

### Stage 8: `live_pending_signoff` → `live_real`

**Who acts:** **CIO (human only)**

**How:** Dashboard button OR CLI `kub strategy approve-live <strat_id> --cio <name>` with an interactive confirm.

**What happens on signoff:**
1. CIO signoff recorded with name + timestamp in `strategies.human_signed_off_by` / `human_signed_off_at`
2. A separate `live_executor_flint` process (NOT an agent — a dedicated Python service) picks up the order flow and routes to the firm's configured live broker (e.g. Hyperliquid API with operator's signing key)
3. `reconciler_flint` now compares expected paper fills to actual broker fills and alerts ops_flint on discrepancies
4. Full kill switch remains — `ops_flint` can demote a live strategy to `paused` at any time without human intervention

**Critical:** No agent has direct write access to the broker API. Only the `live_executor_flint` service, which is auditable and separable.

---

## Reconciliation loops (Dama's "verify algorithm performance matches historical expectations")

Three loops run continuously once a strategy is past backtested:

### Loop A — Paper vs Backtest
Every day that a strategy is in paper_trading or live_simulated:
```
expected_equity_curve = backtest_result.equity_curve
actual_equity_curve = poll_paper_fills + mark-to-market

drift_sharpe = sharpe(actual) - sharpe(expected)
drift_return = cumulative(actual) - cumulative(expected)

if |drift_sharpe| > 0.5 OR |drift_return| > 10%:
    alert ops_flint + create reconciler row
    block further promotion until explained
```

### Loop B — Live vs Paper
Once `live_real`, every day:
```
paper_equity = current paper session's equity (paper keeps running as shadow)
live_equity = real broker equity for this strategy

if |paper - live| / |paper| > 5%:
    alert ops_flint
    if > 10%: auto-pause
```

### Loop C — Live vs Expected Capacity
Per-trade:
```
If fill_slippage > 2× model_slippage for this venue:
    flag; accumulate 5 flags → demote to paper
```

These loops are the reconciler's job. They don't exist yet; see [08-migration.md](./08-migration.md) for when to build.

---

## Where the tokens go (typical session costs, Flint firm)

| Role | Tokens/session | Frequency | Daily burn (10-tick day) |
|------|---------------|-----------|--------------------------|
| researcher_flint (new prompt, tight) | ~25-50k | 3-5× per day | 75-250k |
| qsd_flint | ~30-50k | 1-2× per day | 30-100k |
| qt_flint | ~15-25k | when queue | 30-50k |
| tech_flint | ~0-5k (mostly sync bridge code, not claude) | 1-3× per day | 0-15k |
| infra_flint | ~5-10k | 1× per day | 5-10k |
| ops_flint | ~10-15k | 1× per day | 10-15k |
| risk_flint | ~10k | when promotions pending | 10-30k |
| reconciler_flint | ~15k | 1× per day | 15k |
| attributor_flint | ~20k | 1× per week | ~3k/day avg |

**Total projected burn per Flint firm per day:** ~200-500k tokens. Well within Max-20x daily limits even at the high end.

Historical baseline: our early Phase 3 runs burned 160k tokens on a single researcher session because the prompt was loose and max_turns was high. New prompts target 25-50k. Direct-code submission further reduces tokens because researchers don't need to keep re-explaining the strategy in prose; the code is the spec.
