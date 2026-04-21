# Kubera — phased launch plan

A stage-gated checklist for taking Kubera from nothing to fully autonomous operation on real capital. Use this as a working document: tick the boxes, keep notes, don't skip gates.

**Golden rule:** every phase has exit criteria. Don't advance to the next phase until the current one's criteria are met. Don't add scope mid-phase. If you hit abort criteria, roll back one phase — don't tune around failure.

## Contents

- [Phase 0: Environment setup](#phase-0-environment-setup) — Day -1 to 0
- [Phase 1: Mock-mode shakedown](#phase-1-mock-mode-shakedown) — Day 0, ~2 hours
- [Phase 2: Real-mode single tick (attended)](#phase-2-real-mode-single-tick-attended) — Day 1, ~1 hour
- [Phase 3: Real-mode half day (attended)](#phase-3-real-mode-half-day-attended) — Day 1, ~5 hours
- [Phase 4: Week 1 — attended days, halted overnight](#phase-4-week-1--attended-days-halted-overnight) — Days 2-7
- [Phase 5: Weeks 2-4 — extended attended operation](#phase-5-weeks-2-4--extended-attended-operation) — 3 weeks
- [Phase 6: Daemonized paper-only autonomy](#phase-6-daemonized-paper-only-autonomy) — Week 5+
- [Phase 7: First live_real promotion](#phase-7-first-live_real-promotion) — Month 2-3+ earliest
- [Phase 8: Scaling scope](#phase-8-scaling-scope) — ongoing

---

## Phase 0: Environment setup

**Purpose:** prove the tools work before you touch any agents. Zero risk to anything except your disk.

**Duration:** 1-3 hours the day before launch.

**Prerequisites:** macOS/Linux with Python 3.11+, a Max subscription, 2-10 GB free disk.

**Exit to next phase when:** every checkbox below is ticked and `python tests/test_imports.py` prints `All imports OK.`

**Abort criteria:** if `pip install -e` of Flint fails due to a deep dependency, stop and fix the env. Don't try to skip Flint and wire up a mock — you'll never find the time to undo that shortcut.

### Checklist

- [ ] Both repos side-by-side: `~/code/kubera-dev/{kubera,flint}` (or wherever; doesn't matter, just be consistent).
- [ ] Fresh venv: `conda create -n kubera python=3.11 && conda activate kubera` (or equivalent).
- [ ] Flint installed editable: `cd flint && pip install -e .`
- [ ] Kubera installed editable: `cd kubera && pip install -e .`
- [ ] Pytest installed: `pip install pytest`
- [ ] Ledger scaffolded: `cd kubera && kub init`
- [ ] Data seeded: `python scripts/download_sol_perp_pyth.py` produces ~21.5k hourly + ~899 daily SOL-PERP candles in `data/flint.duckdb`.
- [ ] `flint serve` starts cleanly in a separate terminal and `curl localhost:8000/api/v1/health` returns 200.
- [ ] Standalone test runner: `python tests/test_flint_bridge.py` prints 33 `PASS` + 7 `SKIP` (the 7 skipped ones are pytest-only because they need monkeypatch).
- [ ] Pytest passes: `pytest tests/test_flint_bridge.py` ends with `41 passed`.
- [ ] Caveman plugin installed for token savings on LLM sessions: `claude plugin marketplace add JuliusBrussee/caveman && claude plugin install caveman@caveman`. The scheduler's real-mode researcher and QSD prompts include a caveman activation line — verify once with `grep 'Terse like caveman' orchestrator/scheduler.py | wc -l` (expect 2).
- [ ] Data seeded: `python scripts/download_sol_perp_pyth.py` (~21.5k hourly + ~899 daily candles) AND `python scripts/download_funding_hyperliquid.py` (~21.5k hourly funding rows) both complete; `venue_funding_rates` has at least one venue populated.
- [ ] Original smoke: `python smoke_test.py` ends with `Smoke test passed.`
- [ ] Read end-to-end: `OPERATORS_GUIDE.md`, `RUNBOOK.md`, `CLAUDE.md`. Don't just skim.
- [ ] `echo "$ANTHROPIC_API_KEY"` returns empty.
- [ ] Agents NOT yet registered.

### What you're actually doing

Verifying the tool chain. If `flint serve` can't stay up for 10 minutes, or the data seed doesn't match those counts, you don't have a venv problem — you have a deeper mismatch to diagnose now rather than at 9am Monday.

---

## Phase 1: Mock-mode shakedown

**Purpose:** exercise the entire pipeline with zero LLM tokens and zero external calls. If mock works, the orchestrator + bridge are wired correctly.

**Duration:** 2 hours.

**Prerequisites:** Phase 0 complete.

**Exit to next phase when:**
- A strategy has progressed from `submitted` → `paper_trading` in the ledger.
- Dashboard renders without errors and shows the strategy.
- No tracebacks in the scheduler log.

**Abort criteria:** if any `Tick failed:` line appears in the log besides `BudgetExceeded` (which is expected noise from quota math), stop and debug.

### Checklist

- [ ] Register agents (names are arbitrary but keep them stable):
  ```bash
  kub agent register researcher_primary researcher --signal-quota 5
  kub agent register researcher_backup  researcher --signal-quota 5
  kub agent register qsd_main qsd
  kub agent register tech_main tech
  kub agent register qt_main qt
  ```
- [ ] Lower daily token budget per agent to 100k for the mock run (keeps humans honest later):
  ```bash
  sqlite3 firm/ledger.db "UPDATE agents SET daily_token_budget = 100000"
  ```
- [ ] Run scheduler in mock mode, 10 ticks, 5 simulated days per tick:
  ```bash
  python -m orchestrator.scheduler --mock --interval 2 --max-ticks 10 --simulated-days-per-tick 5
  ```
- [ ] In another terminal, start the dashboard:
  ```bash
  python -m orchestrator.dashboard
  ```
  Open http://127.0.0.1:5000 — confirm it renders.
- [ ] After the 10 ticks finish, run:
  ```bash
  sqlite3 firm/ledger.db "SELECT stage, COUNT(*) FROM strategies GROUP BY stage"
  sqlite3 firm/ledger.db "SELECT category, COUNT(*) FROM rejections GROUP BY category"
  ```
  Expect several strategies across `backtested`, `paper_trading`, maybe `live_simulated`. Rejections should span at least 3 categories.
- [ ] Verify the `is_mock` flag is being used correctly:
  ```bash
  sqlite3 firm/ledger.db "SELECT is_mock, COUNT(*) FROM paper_fills GROUP BY is_mock"
  ```
  Should be all `is_mock=1` (mock mode) with a non-zero count.
- [ ] Clean-slate for Phase 2:
  ```bash
  rm firm/ledger.db
  rm -rf firm/signals/* firm/strategies/* firm/archive/*
  kub init
  ```
  Re-register agents per first step.

### What you're actually doing

Mock mode runs the whole machinery (researcher → QSD → Tech → auto-promoter → paper tick) but every agent is a Python stub. This tells you the ledger schema is right, the state machine flows, the dashboard reads, and the auto-promoter rules fire. It tells you nothing about the prompts or the bridge — that's Phase 2+.

The clean-slate at the end is important: mock fills have `is_mock=1` but if you don't wipe, they'll pollute dashboards for real-mode runs later.

---

## Phase 2: Real-mode single tick (attended)

**Purpose:** prove ONE real tick produces a valid ledger state. This is where the LLM agents come online and burn real tokens for the first time.

**Duration:** 1 hour, fully attended.

**Prerequisites:** Phase 1 exit criteria met + clean ledger. Research agenda NOT yet written (researchers will fall back to hardcoded themes; that's fine for one tick).

**Exit to next phase when:**
- 1-2 signals submitted and at least structurally validated.
- No tracebacks.
- Token usage ≤ 60k for the tick.
- If a Tech session fired, the strategy row has non-NULL `venue_paper_id`.

**Abort criteria:** any Python traceback, or token usage > 100k for one tick (means prompts are runaway).

### Checklist

- [ ] Register ONLY the primary researcher first (1 researcher, 1 QSD, 1 tech). Backup researcher comes in Phase 4.
  ```bash
  kub agent register researcher_primary researcher --signal-quota 5
  kub agent register qsd_main qsd
  kub agent register tech_main tech
  ```
- [ ] Pre-launch checks (in this order):
  ```bash
  echo "$ANTHROPIC_API_KEY"  # empty
  curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/api/v1/health  # 200
  ls firm/HALT 2>/dev/null  # should not exist
  sqlite3 data/flint.duckdb "SELECT COUNT(*) FROM candles WHERE market='SOL-PERP'"  # ≥ 22k
  ```
- [ ] Single real tick with a short interval so scheduler exits fast:
  ```bash
  python -m orchestrator.scheduler --interval 1800 --max-ticks 1
  ```
- [ ] Watch the log live. Expect:
  - `Scheduler starting. mock=False interval=1800s`
  - Possibly `Startup orphan reconciliation: killed N sessions` (N=0 for first run)
  - `Researcher session exit=0` (or similar)
  - If QSD queue was empty (first tick), no QSD session fires — that's fine
- [ ] After the tick, inspect:
  ```bash
  sqlite3 firm/ledger.db "SELECT signal_id, status, asset_class FROM signals"
  sqlite3 firm/ledger.db "SELECT role, exit_code, tokens_used FROM sessions ORDER BY session_id DESC LIMIT 5"
  ```
  You should see one signal, exit_code=0 on the researcher session, tokens_used populated.
- [ ] Read the submitted signal's JSON end-to-end:
  ```bash
  cat firm/signals/sig_*/signal.json | head -50
  ```
  Does the economic hypothesis pass a smell test? If it's a generic "momentum is alpha" claim with no mechanism, your researcher prompt is too lax — we'll tighten in Phase 4 but note it now.

### What you're actually doing

First real burn of Max quota. Only a researcher fires because the approval queue is empty. You're verifying: (a) Claude Code binary is wired, (b) API-key-free billing works, (c) the signal.json shape matches the schema, (d) tokens_used gets logged.

If a Tech session fires (unlikely after tick 1 unless QSD was skipped), your `venue_paper_id` must be populated — that's the bridge working. If it's NULL and the log shows a start_paper error, see RUNBOOK §6.2.

---

## Phase 3: Real-mode half day (attended)

**Purpose:** get the system through at least one full funnel cycle (researcher → QSD → Tech → auto-promoter → paper_trading) while you watch live.

**Duration:** 4-6 hours, fully attended.

**Prerequisites:** Phase 2 exit criteria met.

**Exit to next phase when:**
- ≥ 1 signal has made it all the way to `in_implementation` (= Tech accepted it).
- That strategy has non-NULL `venue_paper_id` and `stage = 'backtested'` or `'paper_trading'`.
- QSD has both approved at least one signal AND rejected at least one, with readable reasoning on each.
- Total Phase 3 token cost ≤ 2M (Max 20x) / 500k (Max 5x). This threshold is BEFORE the token parser fix was real — see the calibration note below.

**Budget calibration note.** Honest token accounting (`input + output + cache_creation + cache_read`, shipped with the Phase 2 fix to `_parse_claude_tokens`) reveals per-tick burn of ~73-180k depending on whether QSD dispatches. A 10-tick Phase 3 run in the wild is 500k-1.5M tokens. The old "≤ 200k total" target was set when Tech was thought to be LLM-driven and cache tokens weren't counted — it's no longer the right gate. Use 2M (Max 20x) as the Phase 3 abort ceiling; for Max 5x, shorten to `--max-ticks 5` to keep burn under 500k and still cover the baseline.

**Abort criteria:**
- QSD approval rate > 50% or < 5% (calibration is way off).
- Any uncaught exception.
- Any strategy reaches `live_pending_signoff` (auto-promoter is broken — see RUNBOOK §4 "paper_days_completed" rules).
- Token burn exceeds the calibrated ceiling for your plan (see above).

### Checklist

- [ ] Write `firm/research_agenda.md` with ONE theme (copy from RUNBOOK §4.2 example or OPERATORS_GUIDE §4.2). One market: SOL-PERP. Daily resolution.
- [ ] Start scheduler in foreground tmux, 10 ticks at 30-min intervals:
  ```bash
  tmux new -s kubera
  python -m orchestrator.scheduler --interval 1800 --max-ticks 10
  ```
- [ ] In a second tmux pane:
  ```bash
  watch -n 60 'sqlite3 firm/ledger.db "SELECT stage, COUNT(*) FROM strategies GROUP BY stage"'
  ```
- [ ] In a third pane, start the dashboard and keep it open.
- [ ] Halt early if token burn exceeds your plan's ceiling (2M for Max 20x, 500k for Max 5x — see calibration note in the exit-criteria block above):
  ```bash
  sqlite3 firm/ledger.db "SELECT SUM(tokens_used) FROM token_usage WHERE usage_date = date('now')"
  sqlite3 firm/ledger.db "SELECT SUM(tokens_used) FROM sessions WHERE started_at >= datetime('now','-6 hours')"
  ```
- [ ] At the end of 10 ticks (or when you halt), do the full RUNBOOK §1 daily ritual manually.
- [ ] Read the QSD reasoning on every decision today:
  ```bash
  sqlite3 firm/ledger.db "
    SELECT t.occurred_at, t.entity_id, t.to_status, t.reasoning
    FROM transitions t
    WHERE t.entity_type = 'signal' AND t.actor LIKE '%qsd%'
    ORDER BY t.occurred_at DESC LIMIT 20
  "
  ```
  Red flags: same reasoning paragraph appearing verbatim across decisions, "approved because metrics look fine" handwaving, or rejection categories not matching the content.
- [ ] Write a Day-1 journal entry in `firm/week1_journal.md` — signals submitted, QSD approvals, any Tech bridge activity, surprises, decisions for tomorrow.

### What you're actually doing

First real end-to-end run. The funnel should complete at least once. You're calibrating your sense of "normal" by reading every decision. Don't change prompts yet — you need more data. Just note what's off.

---

## Phase 4: Week 1 — attended days, halted overnight

**Purpose:** build a baseline of healthy metric ranges over 5-7 days so anomalies stand out later. This phase is about instrumentation, not throughput.

**Duration:** 5-7 days.

**Prerequisites:** Phase 3 exit criteria met.

**Exit to next phase when:**
- 40-100 signals submitted total across the week.
- At least 2 strategies have reached `paper_trading` stage and are receiving real Flint fills (`is_mock=0`).
- QSD approval rate is in 5-30% range (sustainable).
- Token cost ≤ 1M over the week.
- You have written ≥ 5 daily journal entries and ≥ 1 weekly review in `firm/week1_journal.md`.
- You have ≥ 1 decision-log entry in `firm/decisions/` for any prompt or rule change made during the week.

**Abort criteria (any ONE of these):**
- QSD approval rate > 40% or < 3% sustained for ≥ 2 days (calibration broken).
- Zero strategies in `paper_trading` by end of Day 4 (bridge or thresholds are wrong).
- 3+ unexplained errors (operational stability not there).
- Cost > 1M tokens (prompts runaway).
- Any strategy reaches `live_pending_signoff` (auto-promoter too loose; halt and tighten thresholds immediately).

If you abort, it's not failure — it's data. Write a post-mortem in `firm/postmortems/` with root cause, note what you changed, and restart Phase 4 from scratch with a clean ledger.

### Checklist (repeat daily)

**Every morning before resuming:**
- [ ] Remove HALT: `rm firm/HALT`
- [ ] Pre-launch checks from Phase 2 (env, flint serve, HALT file).
- [ ] Start scheduler: `python -m orchestrator.scheduler --interval 1800` (no max-ticks — let it run).
- [ ] Open 3 tmux panes: scheduler log, dashboard, live ledger query.

**Every evening before stopping:**
- [ ] `touch firm/HALT` (scheduler keeps running but stops dispatching).
- [ ] Full RUNBOOK §1 daily ritual (all 7 sub-checks).
- [ ] Journal entry in `firm/week1_journal.md`.
- [ ] Ctrl-C scheduler. Leave HALT in place overnight.

**Friday end-of-week:**
- [ ] Full RUNBOOK §2 weekly ritual (funnel metrics, rejection drift, researcher perf, paper-backtest Sharpe gap, prompt calibration review, agenda review).
- [ ] **First allowed prompt change.** Maximum ONE edit to ONE prompt file. Record in `firm/decisions/`.
- [ ] Week 1 retrospective at the bottom of `week1_journal.md`. Did you hit the exit criteria? Abort criteria? What was surprising?

### What you're actually doing

Generating enough data to understand what "healthy" looks like for your specific deployment. The healthy-range tables in RUNBOOK §4 are starting points; your actual ranges may differ (e.g., your QSD prompt might naturally approve 8% while the table says 10-20%). Week 1 is when you discover those offsets.

Halting overnight isn't paranoia — it's a quota-saver AND a sleep-safety measure (nothing surprising can happen while you're asleep because nothing is happening).

---

## Phase 5: Weeks 2-4 — extended attended operation

**Purpose:** accumulate enough paper-trading history to judge whether strategies have real edge, and exercise the RUNBOOK rituals at rhythm.

**Duration:** 3 weeks.

**Prerequisites:** Phase 4 exit criteria met.

**Exit to next phase when:**
- 30+ days of continuous (attended) operation without a hard incident.
- At least 3 strategies have completed 14+ days in `paper_trading` (so their `paper_sharpe` is statistically meaningful).
- Median paper/backtest Sharpe gap within ±0.3 (backtest isn't systematically lying).
- You've done 4 weekly rituals and 1 monthly ritual from RUNBOOK.
- 2+ decision-log entries documenting prompt or rule tuning with rationale.
- 1+ post-mortem written for a dead strategy (even if boring).

**Abort criteria:**
- Any data integrity issue not recoverable via the RUNBOOK (corrupted ledger you can't restore).
- Paper/backtest Sharpe gap < -0.5 median sustained for 2 weeks (backtests lying systematically).
- Cost > 2M tokens over the month with < 5 strategies reaching `paper_trading`.
- Operator fatigue — if daily rituals are slipping, cadence is too tight; lengthen `--interval` and reduce to 2-3 active days per week rather than 7.

### Checklist

- [ ] Continue the Phase 4 daily rhythm for the full 3 weeks (weekdays 8am-7pm attended, halted nights and weekends).
- [ ] Add a second researcher after Week 2 if Week 1's primary researcher has stable behavior. Give the backup a DIFFERENT theme from the agenda so you can compare themes head-to-head.
- [ ] Weekly rituals every Friday afternoon. Block 60 min. Do not skip.
- [ ] Monthly ritual at Week 4 end. Block 2 hours.
- [ ] First post-mortem when a strategy dies. Use the RUNBOOK §7 template.
- [ ] Start tracking cost-per-live-strategy in `firm/week1_journal.md` → rename to `firm/ops_journal.md` for long-term use.
- [ ] Backup ledger daily (add to crontab):
  ```bash
  # 3am daily backup
  0 3 * * * cp ~/code/kubera-dev/kubera/firm/ledger.db ~/backups/ledger_$(date +\%F).db
  ```

### What you're actually doing

Stress-testing both the system and your discipline. If you can't sustain daily rituals for 3 weeks while the scheduler runs, you won't sustain them when it's daemonized either — and that's when quiet failures cost real money.

The paper-vs-backtest gap is the single most important signal during this phase. A systematic gap means your backtests lie — likely fill-model optimism or regime-specific overfit. If that's true, auto-promotion via `min_paper_sharpe > 0.8` will send overfit strategies into live_simulated, eventually to live_pending_signoff, where you'll approve them against your own better judgment because "the numbers say so." Break that loop early.

---

## Phase 6: Daemonized paper-only autonomy

**Purpose:** let the scheduler run unattended overnight and weekends. System runs without you present, but nothing reaches real capital.

**Duration:** indefinite — this is the steady-state operating mode.

**Prerequisites:** Phase 5 exit criteria met. You trust the system enough to sleep while it's running.

**Exit to next phase when:** a specific strategy has completed the full paper cycle (`paper_trading` → `live_simulated` → `live_pending_signoff`) with metrics that pass the Phase 7 gates.

**Abort criteria (trigger immediate HALT):**
- Any auto-halt implementation fires (daily loss kill, drawdown kill, silent-scheduler kill — see RUNBOOK §5).
- You wake up to more than 2 failed ticks in the log.
- Token quota hit zero overnight (tighten budgets or `--interval`).

### Checklist

**Before daemonizing:**
- [ ] Implement the soft auto-halts from RUNBOOK §5:
  - Daily-loss kill (sum of paper_fills.pnl_contribution_usd over 24h > -2% of notional → touch HALT).
  - Drawdown kill (any live strategy with paper_pnl_usd/initial_capital < -15% → auto-pause).
  - Silent-scheduler kill (no sessions in 3× interval → desktop/Slack notification).
- [ ] Write the launchd plist per OPERATORS_GUIDE §4.3 with `--interval 1800` (not 600 — you're not there yet).
- [ ] Confirm `flint serve` is also daemonized (launchd plist for it too) so it auto-restarts on crash.
- [ ] Daily backup cron is running (check last 3 entries in `~/backups/`).

**Daily:**
- [ ] 10-minute morning check — RUNBOOK §1.1 through §1.7 (scheduler alive, flint serve alive, overnight rejections, bridge errors, stuck paper strategies, human-signoff queue).
- [ ] Read any overnight incident log.

**Weekly:**
- [ ] Full RUNBOOK §2 ritual.
- [ ] At least one meaningful prompt or rule adjustment with decision-log entry.

**Monthly:**
- [ ] Full RUNBOOK §3 ritual.
- [ ] Research agenda review — rotate themes if regime has shifted.

### What you're actually doing

Transitioning from "operator drives" to "operator supervises." The bar for daemonizing is high because the failure modes change — silent failures (scheduler stopped, flint serve died, quota exhausted) replace loud failures (traceback on screen). The auto-halts exist so silent failures become loud.

Do NOT skip implementing the auto-halts. The cost of one weekend of runaway token burn eats more than the cost of the engineering time.

---

## Phase 7: First live_real promotion

**Purpose:** deploy one (ONE) strategy to real capital at minimum viable size. The first live_real is a learning event, not a profit event.

**Duration:** 30-day observation of the live strategy before considering a second promotion.

**Prerequisites:**
- Phase 6 exit criteria met.
- Strategy has been in `live_pending_signoff` for ≥ 7 days with stable metrics.
- You have written a pre-approval review document using RUNBOOK §7 template for this specific strategy.
- Walk-forward Sharpe is REAL, not the 0.5× proxy (RUNBOOK §9.7 must be fully fixed by this point).
- Live funding + withdrawal permissions set up on the chosen venue.

**Exit to next phase when:** 30 days of live operation with live Sharpe > 0 AND within 30% of paper Sharpe.

**Abort criteria:**
- ANY human-signed-off strategy goes > 10% drawdown on real capital → kill immediately, post-mortem before anything else.
- Live Sharpe < 0 for 14 consecutive days → kill, post-mortem.
- Fill-price deviation from paper > 1% on average → something is wrong with the fill model assumptions.

### Checklist

**Before the promotion (pre-approval review):**
- [ ] Read the strategy's entire backtest artifact. Does the equity curve look realistic or monotonic? Monotonic = probable lookahead bias.
- [ ] Read all QSD reasoning in its history. Is the approval defensible in the current regime?
- [ ] Check `paper_pnl_usd` and `paper_sharpe` over the FULL paper history, not just the last week.
- [ ] Compute the paper/backtest Sharpe gap for THIS strategy specifically. Reject if gap < -0.3.
- [ ] Read the pre-registered hypothesis. Has it decayed? (E.g., if it claimed funding arb but funding rates have compressed, edge is gone.)
- [ ] Check capacity: is the researcher's `expected_capacity_usd` at least 10× the notional you're going to deploy?
- [ ] Override `risk_profile.max_position_pct_nav` to `0.005` (0.5% of NAV). Minimum viable size.
- [ ] Document your reasoning in `firm/decisions/YYYY-MM-DD_first_live_<strategy_id>.md`.

**Promotion:**
- [ ] Fund the venue (Drift/Hyperliquid/CCXT) with ONLY the exposure for this strategy. No extra buffer.
- [ ] Set the kill switch aggressively: `live_kill_switch_drawdown_pct: 0.08` (8% — tight).
- [ ] Implement the `deploy_live()` stub if it's still a stub. This is the phase where it must become real (or you use an external live runner).
- [ ] Execute the signoff:
  ```bash
  kub strategy approve <strategy_id> --human-name <you> --notes "<reasoning, with link to decisions/ entry>"
  ```

**First 24 hours:**
- [ ] Watch the first 5 fills live. Compare each fill price to the paper fill expectation. If any fill deviates > 50bps, halt immediately.
- [ ] Dashboard stays open. Alerts enabled (Telegram/Discord via RUNBOOK §7).

**First 30 days:**
- [ ] Daily check of live vs paper fill prices.
- [ ] Weekly comparison of live Sharpe to paper Sharpe for this strategy.
- [ ] Post-mortem written after 30 days regardless of outcome (even if it's making money — especially if it's making money).

### What you're actually doing

Stepping off the cliff. Every previous phase has been reversible; this one isn't, because once real capital is deployed you're exposed to market risk and venue counterparty risk.

The 0.5% NAV size isn't a starting point to scale from — it's a test of whether your whole previous funnel made sense. If a strategy passed 60+ days of attended paper trading with paper_sharpe > 1.0 and it still loses money at 0.5% NAV, the paper-vs-live gap is your problem, not the sizing.

Do NOT promote a second strategy in Phase 7. Wait for 30 days of live data on the first one.

---

## Phase 8: Scaling scope

**Purpose:** once Phase 7 has validated the full funnel with real-money feedback, expand carefully: more markets, more themes, more researchers, larger sizes.

**Duration:** ongoing.

**Prerequisites:** Phase 7 exit criteria met — one strategy has 30 days of profitable or at-least-non-lossy live operation AND post-mortem written.

**Exit criteria:** n/a — this is the steady state.

**Abort criteria:** if the live portfolio's aggregate Sharpe drops below 0 for 30 days, reduce scope (fewer strategies, smaller sizes) rather than tune more aggressively.

### Checklist (ordered; don't skip)

- [ ] **Add a second market to the data store.** `BTC-PERP` via a copy of `scripts/download_sol_perp_pyth.py` with `MARKET = "BTC-PERP"`.
- [ ] **Update research_agenda.md** to add one new theme for the new market. Note the addition in decisions log.
- [ ] **Second live_real promotion** following Phase 7 checklist, still at 0.5% NAV. Different strategy, different market, different theme.
- [ ] After 30 days with 2 live strategies: review correlation between them. If > 0.8, you're double-weighting the same risk; diversify.
- [ ] **Raise size on the FIRST strategy only** to 1% NAV if its 60-day live Sharpe > 0.8.
- [ ] **Third researcher** added only after 2 themes have produced stable live alpha.
- [ ] **Never** have more than one scale-up decision in flight at a time. Size change on strategy A OR new promotion OR new market — pick one, let it bake for 30 days.

### What you're actually doing

Resisting the urge to scale fast. Every scaling decision (new market, new theme, larger size, new researcher) is a new variable in the system's behavior. Changing two at once makes attribution impossible. Change one, wait 30 days, attribute the delta, then change the next.

---

## Reference card: the gates

Tape this to your monitor:

| Phase | Minimum duration | Key gate before next |
|---|---|---|
| 0 Env | 1-3h | All tests pass |
| 1 Mock | 2h | Full funnel completes once, dashboard renders |
| 2 Real/1 tick | 1h | Valid ledger state, tokens < 60k |
| 3 Half day | 5h | Signal reaches `in_implementation`, QSD calibrated |
| 4 Week 1 | 5-7d | 2+ strategies in paper_trading, healthy metric ranges |
| 5 Weeks 2-4 | 3w | 3+ strategies with 14+ paper days, Sharpe gap healthy |
| 6 Daemonize | indef | Auto-halts in place, daily ritual sustainable |
| 7 First live | 30d obs | One strategy survives 30d live at 0.5% NAV |
| 8 Scale | ongoing | One change in flight at a time |

## The hardest rule

**Every phase has a clean rollback path to the previous phase.** If something surprises you, roll back — don't improvise forward. The cost of losing one week of progress is tiny; the cost of building tech debt on top of a misunderstood failure mode compounds for months.

Kubera is an autonomous system. That means YOU decide when to give it autonomy, in exchange for surrendering the ability to catch its mistakes in real time. Keep the surrender gradual.
