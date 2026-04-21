# 02 — Org Structure

## The full org (Flint firm, fully populated)

```mermaid
graph TB
    CIO["🧑 CIO (human)<br/>live_real signoff, capital caps"]
    HOLDING["📋 Kubera Holding Co.<br/>ledger · scheduler · HALT · dashboard"]
    CIO --> HOLDING

    subgraph FLINT["🟣 FLINT FIRM (crypto perps)"]
        subgraph RESEARCH["📚 Research"]
            RSRCH_A["researcher_flint_alice<br/>hypothesis, strategy.py,<br/>preliminary stats"]
            RSRCH_B["researcher_flint_bob"]
            FEAT["feature_flint (opt)<br/>rolling features,<br/>regime flags"]
        end

        subgraph REVIEW["⚖️ Review & Risk"]
            QSD["qsd_flint<br/>hypothesis rigor,<br/>multiple-testing,<br/>prelim-stats sanity"]
            QT["qt_flint<br/>code faithfulness,<br/>fee audit,<br/>implementation review"]
            RISK["risk_flint<br/>position limits,<br/>correlation-to-book,<br/>kill conditions"]
        end

        subgraph CORE["⚙️ Core Development"]
            TECH["tech_flint<br/>backtest runner,<br/>code validator,<br/>strategy filer"]
            INFRA["infra_flint<br/>flint serve health,<br/>store maintenance,<br/>provider setup"]
        end

        subgraph OPS["📡 Operations"]
            OPS_AGT["ops_flint<br/>live/paper monitor,<br/>kill-switch trigger,<br/>alerting"]
            AUTO["auto-promoter<br/>stage machine<br/>(scheduler code)"]
        end

        subgraph POST["🔍 Post-Trade"]
            RECON["reconciler_flint<br/>paper vs backtest,<br/>live vs paper,<br/>drift detection"]
            ATTR["attributor_flint<br/>PnL attribution,<br/>researcher scoring,<br/>regime analysis"]
        end
    end

    HOLDING --> FLINT

    RESEARCH -->|signal.json + strategy.py| REVIEW
    REVIEW -->|approved signal| CORE
    CORE -->|backtested strategy| OPS
    OPS -->|live & paper fills| POST
    POST -->|attribution, quality scores| RESEARCH
    POST -->|promotion eligibility| OPS

    RISK -.->|veto on promotion| OPS
    INFRA -.->|data health| RESEARCH
    INFRA -.->|flint serve up| CORE
```

**ASCII fallback (same thing):**

```
 ┌───────────────────────┐
 │ KUBERA HOLDING CO.    │◄──── 🧑 CIO (human)
 │ ledger · scheduler ·  │
 │ HALT · dashboard      │
 └──────────┬────────────┘
            │
   ┌────────▼─────────────────────────────────────────────────┐
   │                    FLINT FIRM                            │
   │                                                          │
   │   Research          Review & Risk        Core Dev        │
   │   ────────          ─────────────        ────────        │
   │   researcher ───►   qsd ──►  qt  ──►    tech             │
   │   (alice, bob)       │       │           │               │
   │                      ▼       ▼           ▼               │
   │                     risk (veto)         infra            │
   │                                                          │
   │   Operations         Post-Trade                          │
   │   ──────────         ──────────                          │
   │   ops ◄──────────────  reconciler                        │
   │   auto-promoter        attributor ──► back to researcher │
   └──────────────────────────────────────────────────────────┘
```

---

## Role cards

Each role gets: who they are, what they produce, what they consume, when they run, and what stops them.

---

### `researcher_flint_*` (Research team — plural)

**Who:** Claude Code subagents that originate alpha hypotheses for crypto perps. Multiple instances (alice, bob, …) with different daily_signal_quotas. They rotate so no single researcher dominates the submission pool.

**Consumes:**
- `firm/research_agenda.md` — current theme priorities (updated by operator or self-updated between ticks)
- `data/flint.duckdb` — read-only access to all pre-cached market data (candles, funding, orderbook snapshots, OI)
- `firm/ledger.db` — last N rejections per category, recent accepted signals (to avoid redundancy and multiple-testing)
- `.claude/agents/researcher_flint.md` — role prompt

**Produces (one "submission" unit per session):**
- `firm/signals/<sig_id>/signal.json` — hypothesis, mechanism, prelim stats, variant count
- `firm/signals/<sig_id>/strategy.py` — **the Flint Strategy class**, passes `flint.strategy.loader.validate_strategy_code`
- `firm/signals/<sig_id>/prelim_backtest.json` — the researcher's own backtest result, produced with `run_backtest(strategy.py, config)` using the firm's fee model. This is the reproducibility proof.

**Runs when:** `signals WHERE status='under_review' AND platform='flint' COUNT(*) < 3` per tick.

**Stops when:** submission accepted at orchestrator validation OR budget exhausted OR rejection-loop (3 consecutive orchestrator-validator rejections → researcher rests for a tick). Hits daily_signal_quota → stands down for the day.

**Key prompt principles:**
- Explicit theme rotation — pick a theme NOT submitted in the last 5 signals (prevents funding-carry monoculture)
- Pre-register variants before touching data
- Must report both gross and net-of-fees Sharpe
- Must include a sanity-check run of its own strategy through the bridge

---

### `feature_flint` (optional Research support)

**Who:** A single agent that maintains a **feature library** in `firm/features/` — precomputed derived time series (rolling vol, funding z-scores at multiple horizons, cross-market correlations, regime flags). Researchers import from here instead of each recomputing.

**Consumes:** `data/flint.duckdb`

**Produces:** Parquet files under `firm/features/`, indexed by (market, ts). Each file has a README explaining definition + vintage.

**Runs when:** A researcher flags `features_needed: [...]` in a signal's `data_requirements`, or on a weekly schedule.

**Stops when:** feature addition complete. This role is batch-y, not per-tick.

**Why optional:** not needed at current Kubera scale. Add when 2+ researchers are duplicating computation.

---

### `qsd_flint` (Quant Strategy Director — one per firm)

**Who:** The judgment gate. Claude Code subagent. Reads hypothesis + strategy.py + prelim_backtest.json and decides: approve, reject, or send-back-for-revision.

**Consumes:**
- A batch of `signals WHERE status='under_review' AND platform='flint'`
- Each signal's `signal.json`, `strategy.py`, `prelim_backtest.json`
- `.claude/agents/qsd_flint.md` — role prompt

**Produces:**
- `signals.status` update to `approved` or `rejected`
- For rejected: a `rejections` row with `category` (enum) and a reasoning paragraph
- For approved: a transition row with signoff note

**Rejection categories used (extending the current schema):**
- `insufficient_economic_hypothesis` — mechanism vague or hand-wavy
- `multiple_testing_unadjusted_significant` — variant count × IS Sharpe fails Bonferroni
- `overfitting_suspected` — IS-OOS gap unexplained; researcher didn't argue regime stability
- `insufficient_oos_gap` — sample_period.end too recent
- `transaction_costs_kill_edge` — prelim Sharpe collapses once fees applied
- `prelim_not_reproducible` — **new** — strategy.py + config doesn't reproduce prelim_backtest.json within 0.3 Sharpe
- `implementation_diverges_from_hypothesis` — **new** — strategy.py doesn't actually implement the claimed mechanic
- `duplicate_of_live` — signal is a near-variant of a currently-live strategy (correlation_to_existing_book_estimate > 0.7)
- `other` — catch-all with free-text

**Runs when:** `signals WHERE status='under_review' COUNT(*) > 0 AND platform='flint'`.

**Stops when:** queue drained.

**Key principle:** QSD is strict. It prefers false negatives (rejecting a good idea) over false positives (approving a noise fit). A strategy that survives QSD should actually have a hypothesis worth defending to a skeptical portfolio manager.

---

### `qt_flint` (Quant Trader — code-focused review)

**Who:** The implementation review. Separate from QSD because reading code well is a different skill from evaluating research logic.

**Consumes:**
- Signals that QSD already approved and are awaiting Tech
- The `strategy.py` file specifically

**Produces:**
- Either a code-level signoff (no changes needed) or a revision-request with specific diff suggestions, which sends the signal back to `status='under_review'` with a rejection row `implementation_feedback`
- A code-quality score stored on the strategy row (1-5, used later by attribution)

**Runs when:** `signals WHERE status='approved' AND not yet code-reviewed AND platform='flint'`.

**Stops when:** queue drained.

**Checks performed:**
- Strategy class implements the hypothesis (spot-check: does the entry rule in code match the entry rule in the signal's formula field?)
- Transaction costs modeled correctly in the researcher's prelim
- No obvious look-ahead bugs (no `history[-1].close` when candle hasn't closed, no `ctx.get_candles(m, lookback)` being treated as if it included the current candle)
- No unbounded state growth (memory leaks from dicts that grow per-bar)
- No exceptions on the `ctx is None` or missing-data paths

**Optional in early phase:** the current codebase rolls qt into qsd. The split exists as a future refinement; the Flint firm can operate with qsd carrying both responsibilities until volume justifies the split.

---

### `risk_flint` (Risk — per firm)

**Who:** Applies firm-level risk policy. Agent, not human. Has veto power over promotions.

**Consumes:**
- The strategy.py under consideration for promotion
- Current open positions across the firm
- Correlation matrix of existing live strategies' returns
- Firm-level limits from `firm/risk_policy.yaml`

**Produces:**
- Per-strategy `risk_score` (concentration, leverage, correlation-to-book, instrument limits)
- Veto on promotion if any limit would be breached
- Weekly `firm/risk_report.md`

**Runs when:**
- Before any promotion transition (`backtested → paper_trading`, `paper_trading → live_simulated`, `live_simulated → live_pending_signoff`)
- On a weekly schedule to refresh the correlation matrix and risk_report

**Stops when:** review complete.

**Limits it enforces (indicative):**
- `max_position_pct_nav_per_strategy` — per-strategy sizing cap
- `max_gross_exposure_firm` — total gross across all the firm's live strategies
- `max_correlation_to_live_book` — new strategies with >0.7 corr to live book get flagged (not auto-rejected — flagged for CIO review)
- `max_single_market_exposure` — no more than 30% of gross in one market
- `per_venue_limits` — no more than 40% of gross on any one venue

---

### `tech_flint` (Core Development — bridge to execution)

**Who:** Reduced from the current Tech agent. With direct-code submission, Tech's job shrinks dramatically.

**Consumes:**
- Signals with `status='approved'` that passed qt review
- The `strategy.py` file

**Produces:**
- A row in the `strategies` table with backtest metrics (oos_sharpe, walk_forward_sharpe, max_dd, turnover)
- Writes `firm/strategies/<strat_id>/strategy.py` (copy from signal dir, immutable artifact)
- Starts a paper session IF oos_sharpe meets `bt_to_paper` threshold
- Updates the parent signal's status to `in_implementation`

**What Tech explicitly does NOT do (anymore):**
- Template matching (removed — researchers submit code)
- Formula rendering (removed)
- Architecture decisions about the strategy (removed — researcher owns those)

**Runs when:** `signals WHERE status='approved' AND not yet backtested AND platform='flint'`.

**Stops when:** queue drained or budget exhausted.

---

### `infra_flint` (Infrastructure — platform health)

**Who:** A monitoring-and-maintenance agent. Keeps the firm's data stack healthy.

**Consumes:**
- `data/flint.duckdb` for staleness checks
- `flint serve` for HTTP health
- `firm/ledger.db` for any `data_requirements` gaps flagged by researchers

**Produces:**
- `firm/infra_health.txt` — last data timestamp per market, flint-serve uptime, disk free, provider error counts
- When a researcher flags a missing market / data source: kicks off the appropriate download script and files the result
- Alerts (log lines + ledger `infra_event` rows) when data is > 4h stale or flint serve is down

**Runs when:**
- On a 30-min schedule (before researcher tick, to ensure data is fresh)
- On-demand when a signal's `data_requirements.sources` list includes a provider not yet pre-cached

**Stops when:** checks pass or remediation complete.

---

### `ops_flint` (Operations — live + paper monitoring)

**Who:** The live-watcher. Less about new decisions, more about catching problems fast.

**Consumes:**
- `strategies WHERE stage IN ('paper_trading', 'live_simulated', 'live_real')`
- Real-time fills polled from flint serve
- Equity-curve drift from backtest expectations

**Produces:**
- On-call-style alerts on: unexplained drawdown, kill-switch-worthy conditions, venue disconnects, fill rate anomalies
- `firm/ops_journal.md` — human-readable daily log of what happened
- Auto-HALT of individual strategies (NOT the whole firm) when local conditions breach thresholds
- Recommendations to risk_flint for strategy demotion when a paper strategy drifts significantly from its backtest

**Runs when:** on every tick, after paper fills are polled.

**Stops when:** all live/paper strategies pass health checks.

---

### `auto-promoter` (not an agent — scheduler code)

**Who:** A deterministic state machine embedded in `orchestrator/scheduler.py`. Advances strategies through stages when all gate conditions are met.

**Reads from `promotion_rules` table**, scoped by platform (so Flint's bt_to_paper threshold can differ from QC's).

**Promotions it handles:**
- `backtested → paper_trading` — oos_sharpe ≥ threshold AND walk_forward ≥ threshold AND corr < threshold AND `risk_flint.approved`
- `paper_trading → live_simulated` — paper_days ≥ threshold AND paper_sharpe ≥ threshold AND live_paper_gap < threshold AND `risk_flint.approved`
- `live_simulated → live_pending_signoff` — live_simulated_days ≥ threshold AND live_simulated_sharpe ≥ threshold AND `risk_flint.approved`

**Does NOT handle:** `live_pending_signoff → live_real`. That's CIO-only.

---

### `reconciler_flint` (Post-Trade — accuracy checks)

**Who:** Compares what actually happened to what was expected.

**Consumes:**
- `paper_fills` for each strategy in paper_trading or live_simulated
- The strategy's backtested equity curve (stored at backtest time)
- For live_real: actual broker fills + expected paper fills

**Produces:**
- Per-strategy `reconciler_report.json` — variance metrics, identified drift causes
- Flags to `ops_flint` when drift exceeds threshold
- Recommendations to `auto-promoter` when variance is too high to promote further

**Why this matters:** Dama calls out production reconciliation as a major researcher responsibility. The *edge* of a strategy in paper is the best estimate of its live edge. If paper Sharpe is 1.2 and live is 0.4, something is wrong — microstructure impact the backtest didn't capture, fill-quality degradation on the specific venue, or genuine alpha decay. The reconciler is the early warning for all three.

**Runs when:** daily, after the day's paper fills are ingested.

---

### `attributor_flint` (Post-Trade — scoring)

**Who:** The P&L attribution engine. Scores researchers and strategies over time.

**Consumes:**
- All closed trades across all strategies
- Researcher metadata on each signal
- Regime classifications from feature_flint (if present)

**Produces:**
- `firm/attribution/researcher_scores.csv` — per-researcher cumulative live_pnl, strategies_promoted, live_strategies, rejection rate, time-to-live
- `firm/attribution/strategy_scores.csv` — per-strategy total PnL, PnL by regime, Sharpe in each regime, decay rate
- Weekly `firm/attribution_report.md`

**Why it matters:** Over weeks, attribution data lets the operator decide: which researchers to trust more (give bigger quota), which to retire, which strategy types are working in this market environment. Without this, you're blind.

**Runs when:** weekly. Doesn't need to fire per-tick.

---

## Roles NOT in this org (and why)

- **Portfolio Manager.** Merged into `risk_flint`. At Kubera scale, a separate PM role is overkill. When a firm is running 10+ live strategies, split this out.
- **Execution Trader.** Flint handles order routing internally. When Kubera wires live-real to actual brokers, add `executor_flint` (see [07-governance.md](./07-governance.md)).
- **Compliance.** Not needed until live_real with real capital. Then: human, not agent.
- **Quant Developer separate from Tech.** The codebase right now has `tech` doing both "make the strategy runnable" and "run the backtest". With direct-code submission, `tech` is already close to Dama's "Dev" role. No need to split further at Kubera scale.
- **Data Engineer separate from Infra.** Rolled into `infra_flint`. Split later.

---

## Cardinality per firm (Flint, at steady state)

| Role | Count | Notes |
|------|-------|-------|
| researcher | 2-4 | Enough diversity that rotation isn't degenerate |
| feature | 0-1 | Optional; add when duplication costs show up |
| qsd | 1 | Judgment should be consistent |
| qt | 1 (optional, can be merged into qsd) | |
| risk | 1 | Policy-driven; deterministic |
| tech | 1 | Mostly mechanical |
| infra | 1 | Batch-y, not per-tick |
| ops | 1 | Always-on monitor |
| reconciler | 1 | Daily batch |
| attributor | 1 | Weekly batch |

That's 9-11 agents per firm. Scheduler dispatches all of them.
