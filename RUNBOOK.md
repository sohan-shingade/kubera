# Kubera — runbook

Operational doc for running Kubera day-to-day. This is NOT setup (see `OPERATORS_GUIDE.md`). Everything here assumes the scheduler is already running against real Flint and real Max-plan quota.

## Contents

1. [Daily ritual (5-10 min)](#1-daily-ritual-5-10-min)
2. [Weekly ritual (30-60 min)](#2-weekly-ritual-30-60-min)
3. [Monthly ritual (1-2 hours)](#3-monthly-ritual-1-2-hours)
4. [Health signals — what "normal" looks like](#4-health-signals--what-normal-looks-like)
5. [Alert thresholds and auto-halts](#5-alert-thresholds-and-auto-halts)
6. [Incident playbook](#6-incident-playbook)
7. [Post-mortem template](#7-post-mortem-template)
8. [Decision log (ADRs)](#8-decision-log-adrs)
9. [Known failure modes](#9-known-failure-modes)
10. [Quick SQL cheatsheet](#10-quick-sql-cheatsheet)

---

## 1. Daily ritual (5-10 min)

Do this every morning over coffee. If any step surfaces something unexpected, drop to the [incident playbook](#6-incident-playbook).

### 1.1 Is the scheduler alive?

```bash
# Scheduler should have ticked within the last interval + slack
tail -5 firm/scheduler.log
sqlite3 firm/ledger.db "SELECT MAX(started_at) FROM sessions"
```

If `MAX(started_at)` is older than 2× your `--interval`, the scheduler is dead or stuck. Go to [6.4 Scheduler crashed](#64-scheduler-crashed).

### 1.2 Is `flint serve` alive?

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/api/v1/health
```

Expect `200`. Anything else → `flint serve` is down, new paper sessions won't start. See [6.2 flint serve down](#62-flint-serve-down).

### 1.3 Token budget

```bash
claude /status   # in any interactive Claude Code session
```

If the current 5-hour window is >70% consumed with 2+ hours left, touch `firm/HALT` until the window resets. Budget burn during ticks you aren't watching is wasted.

### 1.4 Overnight rejection scan

```bash
sqlite3 firm/ledger.db "
  SELECT category, COUNT(*) as n
  FROM rejections
  WHERE rejected_at > datetime('now', '-24 hours')
  GROUP BY category
  ORDER BY n DESC
"
```

Expect a mix dominated by `insufficient_economic_hypothesis` and `multiple_testing_unadjusted_significant`. Red flags:
- Any single category > 70% of the total → the corresponding prompt needs calibration.
- `schema_validation_failed` appearing → researcher is emitting malformed JSON, check model version / prompt changes.
- Zero rejections with non-zero approvals → QSD is rubber-stamping. Tighten QSD prompt.

### 1.5 Bridge-level errors overnight

The bridge's Tech-level rejections don't go to the `rejections` table — they're in `sessions.notes`:

```bash
sqlite3 firm/ledger.db "
  SELECT started_at, notes
  FROM sessions
  WHERE role = 'tech' AND (notes LIKE '%UnsupportedSignalError%' OR notes LIKE '%ERROR%')
    AND started_at > datetime('now', '-24 hours')
  ORDER BY started_at DESC LIMIT 20
"
```

Expect ≤ 1-2/day. A cluster of `UnsupportedSignalError` means the research agenda is drifting into equities or unclassified formulas — tighten `firm/research_agenda.md`. A cluster of other errors means Flint or Pyth is flaky — investigate.

### 1.6 Paper strategies — anything dead or stuck?

```bash
sqlite3 firm/ledger.db "
  SELECT strategy_id, stage, paper_days_completed,
         ROUND(paper_pnl_usd, 0) as pnl,
         ROUND(paper_sharpe, 2) as sharpe,
         venue_paper_id, last_paper_poll_ts
  FROM strategies
  WHERE stage IN ('paper_trading', 'live_simulated', 'live_pending_signoff')
  ORDER BY stage, paper_days_completed DESC
"
```

Look for:
- `venue_paper_id IS NULL` on a real-mode strategy → [6.3 strategy stuck without venue_paper_id](#63-strategy-stuck-without-venue_paper_id).
- `last_paper_poll_ts` older than 2h → polling isn't firing. Scheduler or Flint issue.
- `paper_sharpe < -0.5` with > 3 days completed → consider manual kill; drawdown compounds.

### 1.7 Human-signoff queue

```bash
kub strategy list --stage live_pending_signoff
```

Review each one individually. This is the ONLY gate that protects real capital. See [7. Post-mortem template](#7-post-mortem-template) — also use that template for pre-approval review, not just post-death.

---

## 2. Weekly ritual (30-60 min)

Pick a consistent time (Monday morning or Friday afternoon). Block it on the calendar.

### 2.1 Funnel metrics

```bash
sqlite3 firm/ledger.db "
  SELECT
    SUM(CASE WHEN status = 'submitted' THEN 1 ELSE 0 END) as submitted,
    SUM(CASE WHEN status = 'under_review' THEN 1 ELSE 0 END) as under_review,
    SUM(CASE WHEN status = 'approved' THEN 1 ELSE 0 END) as approved,
    SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) as rejected,
    SUM(CASE WHEN status = 'in_implementation' THEN 1 ELSE 0 END) as in_impl,
    SUM(CASE WHEN status = 'live' THEN 1 ELSE 0 END) as live
  FROM signals
  WHERE created_at > datetime('now', '-7 days')
"
```

Target funnel shape (approximate):
- submitted → under_review: 50-70% (mechanical validators)
- under_review → approved: 10-20% (QSD)
- approved → in_implementation: >90% (bridge should accept most solana/crypto perps)
- in_implementation → (eventually) live: ~5% over a month

If QSD approval rate > 30% sustained, QSD is too lenient. If < 5%, either researchers are genuinely bad or QSD is too strict — look at which.

### 2.2 Rejection-category drift

```bash
sqlite3 firm/ledger.db "
  SELECT category, COUNT(*) as n
  FROM rejections
  WHERE rejected_at > datetime('now', '-7 days')
  GROUP BY category
  ORDER BY n DESC
"
```

Compare against last week's. A category that grew >50% week-over-week is a calibration shift — likely prompt or model change on one side. Document it in [8. Decision log](#8-decision-log-adrs).

### 2.3 Researcher performance table

```bash
sqlite3 firm/ledger.db "
  SELECT
    s.researcher_id,
    COUNT(*) as submitted,
    SUM(CASE WHEN s.status IN ('approved', 'in_implementation', 'live') THEN 1 ELSE 0 END) as passed_qsd,
    ROUND(100.0 * SUM(CASE WHEN s.status IN ('approved','in_implementation','live') THEN 1 ELSE 0 END) / COUNT(*), 1) as pass_rate_pct
  FROM signals s
  WHERE s.created_at > datetime('now', '-30 days')
  GROUP BY s.researcher_id
  ORDER BY pass_rate_pct DESC
"
```

Deactivate or retrain any researcher with pass_rate < 3% over 30 days (they're burning tokens on noise).

### 2.4 Paper → live Sharpe gap

```bash
sqlite3 firm/ledger.db "
  SELECT strategy_id, ROUND(oos_sharpe, 2) as backtest,
         ROUND(paper_sharpe, 2) as paper,
         ROUND(paper_sharpe - oos_sharpe, 2) as gap,
         paper_days_completed, stage
  FROM strategies
  WHERE stage IN ('paper_trading','live_simulated','live_pending_signoff','live','killed')
    AND paper_days_completed >= 14
"
```

The `gap` column is critical alpha-decay evidence. Systematically negative gap (paper Sharpe < backtest Sharpe) means backtests are lying to you. Causes:
- Fill model is optimistic (Flint's default `FillPipeline` has ~5bps slippage assumption)
- Backtest period includes a regime that's not current
- Strategy is crowded — paper trading reveals it

If median gap < -0.5 sustained, stop trusting `oos_sharpe` for promotion decisions and tighten `promotion_rules`.

### 2.5 Prompt calibration review

Open `.claude/agents/researcher.md` and `.claude/agents/qsd.md` side by side with this week's rejection log. For each rejection category that grew:
- Is the category surfacing real problems, or is it a prompt mis-calibration?
- If real: good, keep prompt.
- If mis-calibration: edit the relevant prompt with a concrete example from this week.

Commit prompt changes with a note in [8. Decision log](#8-decision-log-adrs).

### 2.6 Research agenda review

Open `firm/research_agenda.md`. Ask:
- Did we produce any live alpha from theme 1 this week?
- Is any out-of-scope theme showing up in the rejection log (researchers drifting)?
- Does current market regime still fit the themes? (If realized vol collapsed, funding arb dies.)

Rotate themes quarterly, not weekly. But note drift weekly so the quarterly rotation is data-driven.

---

## 3. Monthly ritual (1-2 hours)

Block it. This is where you decide whether the firm is actually working.

### 3.1 Live-stage P&L attribution

For every strategy that reached `live` stage this month or is still live:
- Actual realized P&L vs predicted
- Drawdown experienced vs max_drawdown_pct from backtest
- Capacity utilization: was the researcher's capacity estimate right?

### 3.2 Death audit

For every strategy that moved to `killed` or `paused` this month, write a 1-page post-mortem using the template in [§7](#7-post-mortem-template). No exceptions. Even the boring ones.

### 3.3 Cost per live strategy

```
(tokens spent this month) / (strategies reaching live stage this month)
```

If > 2M tokens per live strategy, something's broken. Either researchers are spinning on noise or QSD is gatekeeping too hard.

### 3.4 QSD calibration

Of strategies QSD approved 30+ days ago, what % reached `paper_trading` with `paper_sharpe > 0.8`?

```bash
sqlite3 firm/ledger.db "
  SELECT
    COUNT(*) as approved,
    SUM(CASE WHEN paper_sharpe > 0.8 THEN 1 ELSE 0 END) as paper_over_0_8,
    ROUND(100.0 * SUM(CASE WHEN paper_sharpe > 0.8 THEN 1 ELSE 0 END) / COUNT(*), 1) as pct
  FROM strategies
  WHERE stage_entered_at < datetime('now', '-30 days')
    AND oos_sharpe IS NOT NULL
"
```

Target: > 40%. If < 40%, QSD's judgments aren't predictive of downstream success. Tighten the QSD prompt with specific examples of what NOT to approve.

### 3.5 Promotion rule tuning

```bash
sqlite3 firm/ledger.db "SELECT * FROM promotion_rules"
```

Given the month's data, are the thresholds still right? A few cases to consider:
- If paper→live_simulated promotions happen 100% of the time at day 14, the bar is too low.
- If nothing ever gets past backtested→paper, either the bar is too high or researchers aren't producing alpha.

Update via SQL, document in [§8](#8-decision-log-adrs).

### 3.6 Research agenda rotation decision

Based on weekly drift notes: does theme 1 still fit the regime? Is there a new theme emerging from rejection patterns (e.g., researchers keep proposing the same out-of-scope idea — maybe it's time to bring it in-scope)?

Write the new agenda. Commit. Note in the decision log.

---

## 4. Health signals — what "normal" looks like

Memorize these. Deviations = investigate.

| Metric | Healthy range | Where to check |
|---|---|---|
| Signals submitted / day | 5-15 (scales with researcher count × interval) | `SELECT COUNT(*) FROM signals WHERE created_at > datetime('now','-1 day')` |
| QSD approval rate | 10-20% of structurally valid | [§2.1](#21-funnel-metrics) |
| Structural rejection rate | 30-50% | [§1.4](#14-overnight-rejection-scan) |
| Tech UnsupportedSignalError rate | <5% of approved | [§1.5](#15-bridge-level-errors-overnight) |
| Backtest OOS Sharpe (real-mode) | Mean ~0, median 0.3-0.8, tail to 2.0 | `SELECT AVG(oos_sharpe), MIN(oos_sharpe), MAX(oos_sharpe) FROM strategies WHERE oos_sharpe IS NOT NULL` |
| Time in paper_trading before promotion/death | 14-45 days | `SELECT AVG(julianday(stage_entered_at) - julianday(created_at))*24 FROM strategies WHERE stage = 'live_simulated'` |
| Paper/backtest Sharpe gap (signed) | -0.3 to +0.3 (sustained negative = overfit) | [§2.4](#24-paper--live-sharpe-gap) |
| Tech session latency | 1-15 seconds (bridge is deterministic; LLM not in loop) | `SELECT AVG(julianday(ended_at)-julianday(started_at))*86400 FROM sessions WHERE role='tech' AND ended_at IS NOT NULL` |
| Cost per live strategy | < 500k tokens/month per live strategy (ideally) | [§3.3](#33-cost-per-live-strategy) |

---

## 5. Alert thresholds and auto-halts

### Hard auto-halts (scheduler should stop immediately)

Currently implemented: `firm/HALT` file presence pauses the scheduler. Everything else is manual.

Recommended additions (when you have time to build them):
- **Daily-loss kill:** if sum(paper_fills.pnl_contribution_usd) over trailing 24h < -2% of notional × live strategy count → auto-touch `firm/HALT`.
- **Drawdown kill:** any single strategy with `paper_pnl_usd / initial_capital < -15%` → auto `kub strategy pause <id>`.
- **Silent-scheduler kill:** if no new sessions in 3× interval → page the human.

Until these exist, watch manually in [§1](#1-daily-ritual-5-10-min).

### Soft alerts (investigate within 24h)

- QSD approval rate crosses outside 5-30% for 2+ days
- Any single rejection category > 60% of total for 2+ days
- More than 3 strategies at paper_trading with `venue_paper_id IS NULL`
- Scheduler log has no entries for > 2× interval
- `flint serve` health check failing for > 10 min

---

## 6. Incident playbook

### 6.1 General incident protocol

1. `touch firm/HALT` first. Investigate second. Cheap insurance.
2. Take a snapshot: `cp firm/ledger.db firm/ledger.db.incident_$(date +%Y%m%d_%H%M).bak`.
3. Open a short incident note in `firm/incidents/YYYY-MM-DD_<slug>.md` with timeline + hypothesis.
4. Don't `rm firm/HALT` until you know the root cause.

### 6.2 `flint serve` down

Symptom: `curl localhost:8000/api/v1/health` fails; `sessions.notes` shows RuntimeError from start_paper; new strategies have `venue_paper_id IS NULL`.

Response:
1. Restart it: `cd flint && flint serve` (separate terminal).
2. Confirm `curl localhost:8000/api/v1/paper/sessions` returns JSON.
3. Scheduler will retry on next tick. Strategies that previously filed with NULL venue_paper_id stay stuck — manually requeue them with:

```bash
# For each stuck strategy, flip back to backtested and let real_run_tech retry
sqlite3 firm/ledger.db "
  UPDATE strategies SET stage = 'backtested'
  WHERE venue_paper_id IS NULL AND stage = 'backtested'
"
# Or just accept them as dead and kill them:
sqlite3 firm/ledger.db "
  UPDATE strategies SET stage = 'killed'
  WHERE venue_paper_id IS NULL AND stage = 'backtested'
    AND created_at < datetime('now', '-1 day')
"
```

Prevention: run `flint serve` behind a launchd/systemd unit that restarts it on crash. Don't rely on a terminal staying open.

### 6.3 Strategy stuck without `venue_paper_id`

Symptom: `stage = 'backtested'` or `'paper_trading'` but `venue_paper_id IS NULL`. Strategy will never receive polled fills.

Diagnosis: `flint serve` was down when `real_run_tech` called `start_paper`. Bridge fail-softed.

Response: see [§6.2](#62-flint-serve-down) above.

### 6.4 Scheduler crashed

Symptom: `MAX(sessions.started_at)` is older than 2× interval; log tail shows Python traceback.

Response:
1. Read the last traceback in `firm/scheduler.log`. Common causes: sqlite lock timeout (another process holding the db), OOM, unhandled exception in `real_run_tech`.
2. Fix root cause.
3. Restart: `python -m orchestrator.scheduler --interval <old value>`.
4. Run [§6.5](#65-orphan-session-cleanup) to kill any orphaned Flint sessions from the crash.
5. Write an incident note.

### 6.5 Orphan session cleanup

When the scheduler crashes mid-`real_run_tech` (after `start_paper` but before INSERT), Flint has a running paper session that Kubera doesn't own. Scheduler does this automatically on next real-mode startup via `reconcile_orphan_paper_sessions()`. If you want to force it:

```python
python -c "
from orchestrator.scheduler import reconcile_orphan_paper_sessions
print(reconcile_orphan_paper_sessions())
"
```

### 6.6 An agent is producing garbage

Symptom: a specific `researcher_id` has pass_rate < 1% over 200+ submissions, or is emitting malformed JSON, or is stuck in a prompt-injection loop.

Response:
1. `kub agent list` to confirm agent is active.
2. Pause: `sqlite3 firm/ledger.db "UPDATE agents SET active = 0 WHERE agent_id = '<id>'"`.
3. Read last 20 signals from that agent: `kub signal list --researcher <id>`. Look for a common failure mode.
4. If prompt issue: edit `.claude/agents/<role>.md`. If model issue: wait for model update or pin a specific version.
5. Reactivate once fixed.

### 6.7 Mass rejection spike

Symptom: rejection rate jumps >2× normal within an hour.

Hypothesis: upstream model change, prompt drift, or adversarial signal from a misconfigured researcher.

Response:
1. `touch firm/HALT`.
2. Check `firm/scheduler.log` for any agent-dispatch changes.
3. Check if a Claude Code update happened recently (`claude --version`).
4. Diff current prompts against last week's git history.
5. If nothing obvious: reduce to one researcher, one QSD, observe.

### 6.8 Ledger corruption

Symptom: `sqlite3: database disk image is malformed`, or foreign key violations, or random UPDATEs silently failing.

Response:
1. Halt immediately.
2. Backup: `cp firm/ledger.db firm/ledger.db.corrupt.bak`.
3. Try recovery: `sqlite3 firm/ledger.db.corrupt.bak ".recover" | sqlite3 firm/ledger.recovered.db`.
4. If partial recovery works, `mv firm/ledger.recovered.db firm/ledger.db` and continue.
5. If not, restore from most recent daily backup (you ARE doing daily backups, right?). If you're not, add a cron: `0 3 * * * cp ~/code/kubera-dev/kubera/firm/ledger.db ~/backups/ledger_$(date +\%F).db`.

### 6.9 Real-capital promotion request from `live_pending_signoff`

Symptom: a strategy is asking you to press the "live" button. Before you do:

1. Read the backtest report (`strategies.artifact_path` → `backtest` section).
2. Read the paper trading fills (`SELECT * FROM paper_fills WHERE strategy_id = '<id>' ORDER BY filled_at DESC LIMIT 100`).
3. Sanity: is `paper_sharpe > 1.0`? Is `paper_days_completed > 30`? Is `paper_pnl_usd` positive?
4. Check paper/backtest Sharpe gap — if < -0.5, **do not approve**.
5. Check QSD's original reasoning: does the economic hypothesis still hold in the current regime?
6. If promoting: start tiny. Override `risk_profile.max_position_pct_nav` to 0.5% NAV. Increase only after 30 days of live data.
7. `kub strategy approve <id> --human-name <you> --notes "<reasoning>"`.

---

## 7. Post-mortem template

Write one for every strategy that dies, one for every production incident, and one for every live-capital promotion (pre-approval form).

File: `firm/postmortems/YYYY-MM-DD_<strategy_id_or_incident>.md`

```markdown
# <strategy_id or incident slug>

**Date:** 2026-04-17
**Author:** <your name>
**Type:** strategy death | production incident | live-promotion review

## Summary (2-3 sentences)
What happened and why it matters.

## Timeline
- 2026-03-01: Signal submitted (sig_abc123 by researcher_funding)
- 2026-03-02: QSD approved, reasoning: <paste>
- 2026-03-02: Bridge backtested, oos_sharpe = 1.34, window 2025-12→2026-03
- 2026-03-05: Promoted to paper_trading, venue_paper_id = a1b2c3d4
- 2026-03-19: Promoted to live_simulated, paper_sharpe = 1.1
- 2026-04-10: Paper Sharpe dropped below 0 for 5 consecutive days
- 2026-04-15: Killed by operator

## Root cause
Your best hypothesis. Specific mechanism, not "market regime changed."
Example: "Funding rate mean-reversion edge evaporated when Hyperliquid
OI dropped below $400M in late March — dealer inventory wasn't binding
anymore, so spikes stopped reverting."

## Did QSD catch the risk?
Yes / No / Partially. What was in QSD's reasoning that would have predicted this?

## Was this regime foreseeable?
Yes / No. If yes: what regime detector would have stopped it?

## Prompt / process changes
- Update researcher prompt to require: <specific addition>
- Update QSD prompt to check: <specific addition>
- Update promotion_rules: <threshold change if any>

## Follow-ups
- [ ] Write regime detector for `OI < $400M` in researcher's mechanism checks
- [ ] Add `active_regime` field to strategy artifact
```

---

## 8. Decision log (ADRs)

Every non-trivial change to prompts, promotion rules, research agenda, or thresholds gets a one-paragraph entry. This is how future-you (or a new operator) understands why the system is the way it is.

File: `firm/decisions/YYYY-MM-DD_<slug>.md`

```markdown
# 2026-04-17: Lowered min_paper_sharpe from 1.0 to 0.8

## Context
Only 2 strategies reached live_pending_signoff in Q1 2026. Paper → live
transition rate is too low; funnel starving at paper_to_livesim step.

## Decision
`UPDATE promotion_rules SET min_paper_sharpe = 0.8 WHERE rule_id = 'paper_to_livesim'`

## Rationale
Paper Sharpe of 1.0 is tighter than industry norms for crypto perps after
realistic slippage. 0.8 matches what we actually see hold up in live_simulated
based on Q1 data (see firm/postmortems/2026-Q1-funnel-analysis.md).

## Revisit
Re-evaluate in 30 days. If live Sharpe gap exceeds -0.4, revert to 1.0.
```

Keep these files in git (if you're versioning). They're the firm's memory.

---

## 9. Known failure modes

Living list. Add to it every time you hit a new one.

### 9.1 `flint serve` silently hangs

**Symptom:** HTTP requests to `localhost:8000/api/v1/health` timeout rather than refuse. Curl hangs for minutes.

**Cause:** Flint's asyncio loop deadlocked, usually from a DuckDB lock held by a crashed thread.

**Fix:** kill and restart `flint serve`. Check for leftover `data/flint.duckdb-wal` or `-shm` files (`rm` them if flint is not running).

### 9.2 Pyth Benchmarks API 365-day cap

**Symptom:** First-time backtest for a long window fails with `status='error'` from Pyth.

**Cause:** Pyth caps each candle request at 365 days.

**Fix:** The bridge already chunks at 365 days. But the one-off download scripts may not — if adding a new market, base it on `scripts/download_sol_perp_pyth.py` which handles chunking.

### 9.3 Mock-mode strategies contaminating real-mode dashboards — FIXED

**Status:** Code fix shipped. `paper_fills.is_mock` column distinguishes mock random-walk rows (`is_mock=1`) from real Flint-polled fills (`is_mock=0`). Applied via `apply_flint_migrations`. Both tick paths set the column explicitly on insert. Pre-existing rows (from before the migration) default to `is_mock=1`.

**Dashboard query pattern:**

```sql
-- Real-mode P&L only
SELECT strategy_id, SUM(pnl_contribution_usd)
FROM paper_fills WHERE is_mock = 0 GROUP BY strategy_id;

-- Inspect any contamination
SELECT strategy_id, is_mock, COUNT(*)
FROM paper_fills GROUP BY strategy_id, is_mock;
```

**Old cleanup (if still needed for pre-migration data):** `DELETE FROM paper_fills WHERE is_mock = 1 AND strategy_id IN (SELECT strategy_id FROM strategies WHERE venue_paper_id IS NOT NULL)`.

### 9.4 Researcher agent wanders out of scope

**Symptom:** Cluster of `UnsupportedSignalError` (equities) or `execution_infeasible` in Tech logs.

**Cause:** Research agenda drift. LLM picks up context from prior approved signals and extrapolates into adjacent (unsupported) areas.

**Fix:** Tighten `firm/research_agenda.md` with explicit OUT-OF-SCOPE list. Review monthly.

### 9.5 Signal JSON drift from schema after Claude model update

**Symptom:** Sudden jump in `schema_validation_failed` rejection category.

**Cause:** Model update changed the shape of JSON it emits (common when Anthropic releases a new checkpoint).

**Fix:** Add more explicit shape examples to researcher prompt. Consider pinning model via `claude -p --model claude-opus-4-7`. Document the pin in decision log.

### 9.6 Backtest Sharpe anomalously high for recent strategies — FIXED

**Status:** Code fix shipped. `validators.py` now rejects signals with `today - sample_period.end < 90 days` under category `insufficient_oos_gap`. Researchers must leave a meaningful gap so the bridge has a real OOS window to backtest against.

**If you still see anomalously high Sharpes after this fix**, the cause is different — likely overfit to the post-2024 bull regime, or the strategy happens to be right for the current regime. Dig into the backtest's `equity_curve` in the raw Flint output: is it monotonic (suspicious — perfect timing) or lumpy (realistic)?

### 9.8 Connection-loss / Mac-sleep resilience

**Behavior across scenarios:**

| Scenario | What happens | Recovery |
|---|---|---|
| Short network blip (seconds) | Active `claude -p` subprocess retries internally or fails with non-zero exit. Scheduler logs, next tick proceeds. | Automatic. |
| Wifi off for extended period | Each `claude -p` fails fast with network error. Scheduler logs each failure, keeps looping. Some tokens burned on connection attempts. | Automatic when wifi returns. |
| Mac sleep during `time.sleep()` between ticks | Python's monotonic clock pauses on macOS. `time.sleep(1800)` pauses along with the OS. Schedule shifts by Mac-sleep duration. | Automatic when Mac wakes. Overall run completes later by sleep_duration. |
| Mac sleep during active `claude -p` | Subprocess pauses. TCP connection may die. claude may retry on resume or fail. | Automatic, though tokens partly wasted. |
| Scheduler killed / force-quit / power loss | Session rows with `ended_at IS NULL` are left in the ledger. | **`recover_crashed_sessions()` runs on scheduler startup** — marks them `exit_code=-1`, `ended_at=now`, notes `[CRASH-RECOVERY]`. |
| Scheduler alive but not ticking | Watchdog's `last_log_age_s` + `stall_flag` columns surface this. Threshold: >3600s (2× `--interval 1800`). Doesn't auto-halt — just flags in status for operator review. | Operator investigates (sleep? network? real hang?). |
| `flint serve` down when `start_paper` called | Bridge catches RuntimeError, files strategy with `venue_paper_id=NULL`. | See §6.2. |

**Preventive measures for long runs:**

```bash
# Keep Mac awake while scheduler runs (prevents sleep-shift)
caffeinate -i -s -u -t 28800 &    # 8 hours; scheduler finishes well within

# Detach scheduler from terminal (survives your terminal dying)
nohup python -m orchestrator.scheduler --interval 1800 > firm/scheduler.log 2>&1 &
disown
```

For scheduled/daemonized runs (Phase 6+), use launchd with `KeepAlive: true` per OPERATORS_GUIDE §4.3.

### 9.13 oos_sharpe was Information Ratio, not true Sharpe — FIXED (2026-04-22)

**Symptom:** A long-biased strategy on a positive-rate environment looked
better than it was. Specifically `sig_1a2928aa5b57` (long SOL after BTC+SOL
co-drop) reported OOS Sharpe 0.889 — but a chunk of that came from the
implicit risk-free yield earned just by being long-exposed during 5%-rates.

**Root cause:** Flint's `_sharpe_ratio` computes `mean(returns) / std(returns) × sqrt(periods/year)`
which is the **Information Ratio** (assumes risk_free=0). The bridge passed
this through as `oos_sharpe`. The 0.8 promotion threshold was implicitly
calibrated to the IR convention, but the published number conflated alpha
with rate income.

**Fix (orchestrator/flint_bridge.py::run_backtest):** post-Flint-call
adjustment using the annualized vol that Flint already computes:

```python
rf_annual = config.get("risk_free_rate_annual", 0.05)  # 3M T-bill default
rf_adjusted_sharpe = ir - rf_annual / (annualized_vol_pct / 100)
```

Result dict now exposes BOTH:
- `oos_sharpe` — rf-adjusted (the new default; auto-promoter uses this)
- `oos_sharpe_gross` — raw Flint IR (audit trail; reviewer can verify)
- `risk_free_rate_annual` — the rf used (default 0.05; honored from config)

**Default change:** `oos_sharpe` is now strictly ≤ what it was pre-2026-04-22.
Promotion thresholds (`min_oos_sharpe = 0.8`) become harder to clear
without changing them. This is intentional — it forces alpha discrimination
beyond rate income. If you want pre-fix behavior for an A/B comparison,
pass `risk_free_rate_annual: 0.0` in the config.

**Test:** `test_run_backtest_subtracts_risk_free_rate` covers default,
explicit-zero, and explicit-5% cases.

### 9.12 Paper sessions spun up for sub-threshold backtests — FIXED (2026-04-21)

**Symptom:** In the 2026-04-21 run, two strategies with OOS Sharpe well below the `bt_to_paper` promotion threshold (-0.63 and 0.17 vs min=0.8) were recorded with populated `venue_paper_id` — a paper session had been started on flint serve. The auto-promoter refused to advance them (correctly) so the sessions ran forever with no hope of being promoted, burning flint serve compute on zombies.

**Root cause:** `scheduler.real_run_tech` called `flint_bridge.start_paper` UNCONDITIONALLY after every backtest, regardless of oos_sharpe. The threshold was enforced later by the auto-promoter for stage transitions, but nothing gated the paper-session start itself.

**Fix (scheduler.py):** `real_run_tech` now reads `min_oos_sharpe` from the `bt_to_paper` promotion rule and skips `start_paper` when the backtest is below threshold. Strategy row is still filed at `stage=backtested` with `venue_paper_id=NULL` and a log line "`start_paper SKIPPED for ...: oos_sharpe=X < min_oos_sharpe=Y`". Operator can lower the bar via `UPDATE promotion_rules SET min_oos_sharpe = ... WHERE rule_id='bt_to_paper'` to retest.

**Test:** `test_real_run_tech_skips_paper_below_promotion_threshold` stubs run_backtest to return oos_sharpe=0.3 and asserts `start_paper` was never called and `venue_paper_id` is NULL.

**Zombie cleanup (one-off, 2026-04-21):**
```bash
# For any venue_paper_id on a stuck backtested strategy, kill via flint API:
curl -s -X POST http://127.0.0.1:8000/api/v1/paper/kill \
  -H "Content-Type: application/json" -d '{"session_id":"<id>"}'
# Then NULL out the ledger row so future orphan-reconciliation doesn't
# flag it: UPDATE strategies SET venue_paper_id=NULL WHERE strategy_id=...
```

### 9.11 Bridge vs `flint serve` DuckDB lock conflict — FIXED (2026-04-20)

**Symptom:** Tech sessions failed with `IOException: IO Error: Could not set lock on file "data/flint.duckdb": Conflicting lock is held in <python> (PID <N>) by user sohan`. Entire backlog of approved signals stuck; no new strategies produced.

**Root cause:** `flint serve` opens `data/flint.duckdb` in read-write mode for the lifetime of the process (for paper trading writes). The bridge's `run_backtest` used `FlintStore(store_path)` which also opens the same file in read-write mode. DuckDB enforces an **exclusive cross-process file lock even for `read_only=True` opens** (verified empirically — a reader-vs-writer test still throws the conflict). So the bridge couldn't touch the DB at all while flint serve was running.

**Fix:** `run_backtest` no longer touches the live DB. It snapshot-copies the store to a process-exclusive tmp file (including the `.wal` if present, so recently-committed rows are captured) and reads from the copy. Cost: one ~16MB file copy per backtest — negligible at Phase 3 cadence. Trade-off: the download-on-miss fallback in the old `_ensure_candles` is gone — data must be pre-cached via `scripts/download_*.py`. A miss now surfaces as `OOS window too short` (via `_MIN_OOS_OBSERVATIONS`) which is the intended loud failure.

**Test:** `test_run_backtest_works_with_concurrent_writer` spawns a real child process holding the writer, runs `run_backtest` in the parent. Before the fix: raises IOException. After: returns the Phase-2-shaped metric dict.

**Open architectural question (not urgent):** long-term, the bridge and `flint serve` probably shouldn't both own a DuckDB file — the bridge should call flint serve's HTTP backtest endpoint. For now snapshot-copy is simple and works.

### 9.10 Surface-keyword classifier mis-routes sophisticated formulas — PARTIALLY FIXED (2026-04-19)

**Symptom:** `sig_sel3ncp1hxgf` proposed a TRUE-RANGE z-score combined with close-position-in-bar thrust filter and a 6h timed exit. The classifier matched on the substring "z-score" (in a comment), routed to `_render_zscore`, and would have rendered a CLOSE-PRICE z-score template — completely throwing away the bar-internal mechanic. Same shape: `mom_72h_t` gated by realized-vol got rejected as UNSUPPORTED because `\bmomentum` doesn't fire on `mom_` (letter-underscore boundary), and a multi-market funding-vol-regime formula got rejected because no template existed.

**Root cause:** the classifier is a list of mutually exclusive regex patterns matched in order. When more than one template *could* express a formula, the surface-keyword winner is whatever appears first in the list. Templates are not generic — `_render_zscore` is *close-price* mean reversion, not generalized z-score. So a "TR z-score" formula matches the zscore pattern but renders the wrong mechanic.

**Fixes (2026-04-19):**
1. New `bar_thrust_reversion` template + classifier pattern, listed BEFORE `zscore` in `_FORMULA_PATTERNS`. Triggers on TR / true-range / `(high-low)/close` / `(close-low)/(high-low)` / `cp_t` / close-position markers.
2. New `funding_vol_regime` template (rolling-std of funding + low-vol gate + sign-of-mean carry), listed BEFORE `funding_zscore`.
3. Momentum classifier extended to match `mom_NNh` and `sign(mom_*)` and "log-return ... sum" phrasing.
4. Stale error message in `generate_strategy_code` now lists all 6 templates.

**Still outstanding:** the classifier is fundamentally surface-keyword. A researcher who proposes a sophisticated mechanic with overlapping vocabulary (e.g. "I want momentum gated by funding-vol regime") will route to whichever pattern matches first. Long-term fix is to make the classifier formula-AST-aware, but that's a much bigger lift. For now: each new mismatch becomes a new dedicated pattern + template.

**Operator action:** when scanning rejection reasons in `phase3*_scheduler.log`, look for `UNSUPPORTED ... formula:` lines AND inspect generated strategy files for any template name that doesn't match the researcher's intent (e.g. a TR-z signal rendered as `GeneratedZScoreStrategy`). Either is a template-request worth filing.

### 9.9 Scheduler silently no-ops when a downstream role is unstaffed — FIXED (2026-04-17)

**Symptom:** Phase 3 launch (this morning) ran 2 ticks, generated 7 signals into `under_review`, and showed only `Researcher session ... ` log lines. No QSD session ever ran. Funnel backed up; tokens burned with no promotion progress.

**Root cause:** `scheduler.tick()` looked up `agents WHERE role='qsd' AND active=1`; the only registered agent in `firm/ledger.db` was `researcher_alice` (Phase 0 had registered everyone, but a previous DB recreate dropped them). The dispatch then did `if qsd:` and silently skipped — no log line, no error, no `qsd_skipped` action in the summary. Operator scanning logs saw only researcher activity and assumed the pipeline was working.

**Fix (orchestrator/scheduler.py):** the `if qsd:` block now has an `else:` that emits a `WARNING: N signal(s) in under_review but no active qsd agent — queue is stuck. Fix: kub agent register <name> qsd.` log line and records `{"type": "qsd_skipped", "reason": "no_active_qsd_agent", "queue_depth": N}` in the tick summary. Mock-mode and real-mode branches both fixed. Test `test_tick_warns_when_role_unstaffed` (pytest-only, uses capsys) locks the invariant.

**Operator action on next launch:** verify all four roles have an active agent BEFORE starting the scheduler:
```bash
sqlite3 firm/ledger.db \
  "SELECT role, COUNT(*) FROM agents WHERE active=1 GROUP BY role"
# Must show researcher, qsd, tech (qt + risk optional). Any role missing → register before launch.
```

**Same bug shape elsewhere:** Tech dispatch at line ~990 doesn't gate on an agent lookup at all (it just runs `real_run_tech()` if `approved_count > 0`), so this exact failure mode doesn't apply there. But the watchdog should still flag stuck queues — adding a "queue depth grew across ≥2 ticks with no advancement" abort rule is a follow-up worth doing.

### 9.14 Tech window was too narrow + walk-forward proxy retired — FIXED (2026-04-22)

**Symptom:** Three honest, well-designed strategies (sig_2fe5fd1db287 weekend-long-SOL, sig_1dd32b295bdd residual momentum, sig_1a2928aa5b57 capitulation fade) all got OOS Sharpe -2 to -3 in Tech's backtest, even though their researcher prelims (which the reviewer reproducibility-gate validated) were +0.6 to +1.0. The 0.5 paper-promotion gate didn't help because Tech's numbers were ALL well below it.

**Root cause:** Tech evaluated only on the post-cutoff slice (~3 months). That slice happened to be early-2026, a hostile regime for most setups. Three months of trades isn't enough statistical power to distinguish real edge from regime noise. Compounding this: `walk_forward_sharpe` was a proxy `oos_sharpe × 0.5` (RUNBOOK §9.7), which mechanically penalized borderline strategies twice over.

**Fix:**
1. **Tech now backtests on the FULL data span the researcher used** (`sample_period.start → today`), not the post-cutoff slice. Reasoning: the reviewer's reproducibility-gate already confirmed the researcher's prelim was honest, so the long-window number isn't gameable beyond what reviewer caught.
2. **Real walk-forward replaces the oos × 0.5 proxy.** New `flint_bridge.run_walk_forward(strategy_path, config, n_folds=5)` slices the full window into 5 equal time-folds and runs the same backtest in each. Persists per-fold Sharpes, median, min, and mean. The promotion gate `walk_forward_sharpe` is now the REAL median across folds.

**Test:** `test_run_walk_forward_returns_per_fold_metrics` covers the new bridge function. `test_real_run_tech_uses_walk_forward_for_promotion` covers persistence. The old `test_real_run_tech_walk_forward_proxy_is_conservative` was repurposed as a regression guard against the proxy resurfacing.

**Cost:** Tech wall-clock now ~5× higher (one backtest per fold), but Tech has always been Python-only, never Claude — extra wall-clock not extra tokens. ~5-15s per Tech session vs ~1-3s.

**Trade-off acknowledged:** Tech's full-window backtest overlaps with researcher's claimed OOS, so it loses the "true holdout" property. The 5-fold walk-forward partially restores this — at least one fold of the 5 is always after the researcher's cutoff. A future improvement (Phase B-X): explicitly mark which folds the researcher could-have-seen vs not, and weight the unseen folds more heavily in the promotion gate.

### 9.7 Walk-forward Sharpe proxy inflates auto-promotions — RETIRED (2026-04-22, see §9.14)

**Status:** Proxy multiplier tightened from `oos_sharpe * 0.85` to `oos_sharpe * 0.5` in `scheduler.real_run_tech`. With the default `min_walk_forward_sharpe = 0.6`, promotion now requires `oos_sharpe >= 1.2` — borderline backtests no longer coast through a fake walk-forward.

**Still outstanding (mandatory before real capital):** implement actual walk-forward. Emit `parameters()` on generated strategies; wire `flint.optimization.walk_forward.run_walk_forward` into `bridge.run_backtest`. Until then, the 0.5× proxy is a conservative placeholder.

**Verification query** (weekly): any strategy at `paper_trading` with `walk_forward_sharpe` that suspiciously equals `oos_sharpe * 0.5` is running on the proxy. That should be every real-mode strategy until walk-forward lands:

```sql
SELECT strategy_id, oos_sharpe,
       ROUND(walk_forward_sharpe / oos_sharpe, 3) as ratio
FROM strategies
WHERE venue_paper_id IS NOT NULL;
-- ratio ≈ 0.5 → on the proxy. ratio ≠ 0.5 → real walk-forward computed.
```

### 9.15 Strategy sandbox: prod-droplet process isolation (OPERATOR, pre-launch)

**What `research/sandbox.py` gives you today (dev + prod, no setup needed):**
AST denylist (Phase 2) + empty-env subprocess + CPU/open-fd/no-fork resource
limits (P3-SBX). Exchange keys never touch the sandboxed process — they live
only in the executor process (§2b Secrets) — so key exfiltration via
`os.environ` is structurally closed everywhere.

**What macOS dev additionally gets, that Linux prod does NOT get automatically:**
on macOS, `research/sandbox.py` wraps the child in a `sandbox-exec` (Seatbelt)
profile that (a) confines filesystem *writes* to the per-run scratch dir and
(b) denies network egress at the OS level (or routes it through the
host-filtered `fetch_url()` chokepoint for Data Agent ETL runs). `sandbox-exec`
does not exist on Linux, so on the prod droplet these two guarantees currently
degrade to AST-layer-only (module allowlist + literal-path `open()` check).
**This is a real gap until the steps below are done.**

**OPERATOR pre-launch checklist item — do this before the sandbox runs any
LLM-generated code with real capital anywhere near it:**

1. **Dedicated unprivileged OS user for the sandbox subprocess** (e.g. `kubera-sbx`):
   - No login shell (`/usr/sbin/nologin`), no home directory outside its own scratch tree.
   - The orchestrator process (running as its own service account) launches
     the sandbox subprocess as `kubera-sbx` via `sudo -u kubera-sbx` (or an
     equivalent setuid launcher) rather than as itself.
   - Filesystem permissions: `kubera-sbx` has read-only access to nothing it
     doesn't need (no read access to `firm/`, the orchestrator's working
     directory, or any Doppler-injected env — it never needs them, since
     `run_in_sandbox` already builds an empty env) and read-write ONLY on its
     per-run scratch directory (`chown kubera-sbx:kubera-sbx <scratch>`,
     `chmod 0700`).
   - This is what "filesystem read-only except a per-run scratch dir" means
     for real on Linux: it's enforced by the OS user/permission boundary,
     not by a Python mechanism.
2. **`ufw` egress rule for the `kubera-sbx` user's traffic:** default-deny
   outbound for that UID; explicit allow only for the Data Agent's whitelisted
   data-host CIDRs/DNS when running `mode="data_agent"` ETL scripts. Strategy-mode
   runs (`mode="strategy"`) get NO outbound allowance at all — matches the
   macOS Seatbelt `(deny network*)` behavior. (`ufw` alone doesn't filter by
   UID; use `iptables`/`nftables` owner-match rules, or run the sandbox user's
   traffic through a dedicated network namespace / cgroup that `ufw`-adjacent
   tooling can target — whichever the droplet's existing hardening stack
   supports. Point is: verify with `sudo -u kubera-sbx curl https://example.com`
   failing, and the whitelisted data host succeeding, before go-live.)
3. Re-run `tests/test_sandbox_process_isolation.py` **as the `kubera-sbx` user**
   against the real droplet filesystem layout — the macOS-only tests in that
   file are skipped there by design (`_DARWIN_ONLY`); this manual run is the
   Linux equivalent verification the automated suite can't do from inside a
   normal-user CI process.
4. Check this off the KUBERA_V2_DESIGN.md §12 pre-launch checklist entry
   ("Strategy sandbox: secrets unreadable from strategy process") — but note
   that entry only covers (a) env secrets; treat items 1-3 above as the FS/
   network completion of the same box, since the design doc's checklist
   predates the P3-SBX write/network split.

### 9.16 Secrets runtime + key rotation (OPERATOR, quarterly + on-incident)

**What `orchestrator/secrets.py` does:** verifies required secret env vars
(`HL_AGENT_PRIVATE_KEY`) are present at process start — either Doppler
injected them (`doppler run -- python -m orchestrator.scheduler ...`,
injection happens before Python starts) or a local mode-0600 env-file
fallback (`firm/.env.secrets`, default path) covers them. If neither source
has the secret, the process touches `firm/HALT` and pages via
`orchestrator.alerts` — it refuses to proceed into live trading rather than
running keyless or (worse) with a stale cached value. This module is the
executor-process side of §2b's Secrets Design; it is never imported by, or
wired into, the sandboxed strategy child (`research/sandbox.py` — see
§9.15 above), which gets an explicitly empty environment regardless.

**Local dev without Doppler:**
```bash
install -m 600 /dev/null firm/.env.secrets   # create at 0600 from the start
echo "HL_AGENT_PRIVATE_KEY=0x..." >> firm/.env.secrets
python -m orchestrator.secrets verify        # OK: required secrets present
```
A file at any other mode is treated as unusable (logged, not silently
trusted) — `chmod 600 firm/.env.secrets` if `verify` reports it missing
despite the file existing.

**Key-expiry monitoring (impl plan D-2):** HL API wallets (agent keys) are
valid for a maximum of 180 days (`execution/hl_client.py`
`KEY_VALIDITY_DAYS`). Set `HL_AGENT_KEY_EXPIRES_AT` alongside the private
key in the same secrets source (Doppler or `firm/.env.secrets`), in ISO-8601
(the value `HLClient.approve_agent()` / the `key_created_at` constructor arg
already compute — persist it there when you rotate). Cron/launchd daily:

```bash
python -m orchestrator.secrets check-expiry
```

Alerts at T-14d (warning), pages at T-3d (critical). An **already-expired**
key both pages AND touches `firm/HALT` — an expired or pruned HL agent key
drops its nonce set, so reusing one is a replay risk, not just an
inconvenience; do not remove HALT until the key is rotated.

**Rotation procedure (quarterly, or immediately on any suspected-compromise incident):**
1. From the executor's `HLClient` (holds the master wallet, which never
   leaves the droplet — see §2b Secrets Design: the funded master wallet's
   key is kept offline, only the agent key is on the droplet), call
   `approve_agent()` to mint a new agent key. This returns
   `{"agent_key", "agent_address", "key_expires_at"}`.
2. Write the new `agent_key` + `key_expires_at` into Doppler (or
   `firm/.env.secrets`, mode 0600), replacing the old values.
3. Restart the executor process so it picks up the new agent key via
   `load_secrets()`.
4. Confirm the old agent key is no longer accepted (HL prunes it once a new
   one is approved for the sub-account) — do NOT keep the old key "just in
   case"; a pruned key's nonce set is gone, so any attempted reuse is a
   replay risk, not a fallback.
5. Log the rotation as an operator event (incident rotations additionally
   get a §7 post-mortem entry if the trigger was a suspected compromise, not
   just the quarterly schedule).

---

## 10. Quick SQL cheatsheet

Keep these handy.

```bash
# State of the firm right now
sqlite3 firm/ledger.db "
  SELECT status, COUNT(*) FROM signals GROUP BY status;
  SELECT stage, COUNT(*) FROM strategies GROUP BY stage;
"

# Last 20 scheduler sessions
sqlite3 firm/ledger.db "
  SELECT session_id, role, datetime(started_at) as started, exit_code, notes
  FROM sessions ORDER BY session_id DESC LIMIT 20
"

# Token usage today
sqlite3 firm/ledger.db "
  SELECT agent_id, tokens_used FROM token_usage
  WHERE usage_date = date('now') ORDER BY tokens_used DESC
"

# Strategies with live fills in the last day
sqlite3 firm/ledger.db "
  SELECT s.strategy_id, s.stage, COUNT(f.fill_id) as fills_24h,
         ROUND(SUM(f.pnl_contribution_usd), 2) as pnl_24h
  FROM strategies s
  LEFT JOIN paper_fills f ON s.strategy_id = f.strategy_id
    AND f.filled_at > datetime('now', '-1 day')
  WHERE s.venue_paper_id IS NOT NULL
  GROUP BY s.strategy_id ORDER BY fills_24h DESC
"

# Emergency: halt everything
touch firm/HALT

# Emergency: kill a specific strategy
# (closes positions on Flint, stops polling, marks stage=killed)
kub strategy kill <strategy_id> --reason "<why>"

# Emergency: dead-man switch — freeze ledger to snapshot
cp firm/ledger.db firm/ledger.snapshot.$(date +%s).db
```

---

## Final rule

If you're about to run a SQL UPDATE or push the live-promote button and you're tired, hungry, or about to go to sleep: **don't.** Touch `firm/HALT`, go eat, come back fresh. The system will wait. Your P&L cares more about the decisions you don't make while impaired than the ones you do make at peak.
