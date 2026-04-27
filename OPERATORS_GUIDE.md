# Kubera — operator's guide

From zero to an autonomous quant research firm running on your own Max subscription. This is the document you'll actually follow, in order, when you sit down to set it up.

> **Already set up?** This guide is for setup + first-run. Three companion docs:
> - [`LAUNCH_PLAN.md`](./LAUNCH_PLAN.md) — phased stage-gate checklist from first install to autonomous real-capital operation. Start here if you're going live.
> - [`RUNBOOK.md`](./RUNBOOK.md) — daily/weekly/monthly rituals, incident response, post-mortem templates, known failure modes. Reference continuously.
> - [`CLAUDE.md`](./CLAUDE.md) — system overview, the mandatory bug-loop discipline for fixes.

## Contents

1. [Download and project layout](#1-download-and-project-layout)
2. [Install and first-run verification](#2-install-and-first-run-verification)
3. [Build the Flint bridge with Claude Code](#3-build-the-flint-bridge-with-claude-code)
4. [Kick off autonomous operation](#4-kick-off-autonomous-operation)
5. [Monitor performance over time](#5-monitor-performance-over-time)  *(→ superseded by RUNBOOK.md §1-4)*
6. [When things go wrong](#6-when-things-go-wrong)  *(→ superseded by RUNBOOK.md §6-9)*
7. [Growing beyond the POC](#7-growing-beyond-the-poc)

---

## 1. Download and project layout

You'll have two repos side-by-side: `kubera` (the firm) and `flint` (your trading framework). Keep them as siblings under one parent directory.

```
~/code/kubera-dev/
├── kubera/            # this bundle, unzipped
└── flint/             # your existing github.com/sohan-shingade/flint
```

Unzip the Kubera bundle to `~/code/kubera-dev/kubera`. If you haven't cloned Flint locally, do it now:

```bash
mkdir -p ~/code/kubera-dev
cd ~/code/kubera-dev
# unzip kubera-v1.zip here
git clone https://github.com/sohan-shingade/flint.git
```

**What's in the Kubera bundle:**

```
kubera/
├── CLAUDE.md                         # oriented summary for Claude Code sessions
├── pyproject.toml                    # installs the `kub` CLI
├── requirements.txt                  # jsonschema + flask
├── .claude/agents/                   # role prompts for Claude Code
│   ├── researcher.md
│   ├── qsd.md
│   ├── tech.md
│   ├── qt.md
│   └── risk.md
├── orchestrator/                     # the core Python
│   ├── __init__.py                   # submit_signal, human_approve_live, state transitions
│   ├── cli.py                        # `kub` entry point
│   ├── ledger.py                     # SQLite schema, promotion rules
│   ├── validators.py                 # mechanical filters (schema, vagueness, bias)
│   ├── scheduler.py                  # autonomous tick loop (mock + real modes)
│   └── dashboard.py                  # Flask web UI
├── schemas/                          # JSON schemas for signals, strategies, rejections
│   ├── signal.schema.json
│   ├── strategy.schema.json
│   └── rejection.schema.json
├── firm/                             # runtime artifacts (empty to start)
│   ├── signals/                      # live signal artifacts go here
│   ├── strategies/                   # live strategy artifacts go here
│   ├── archive/                      # rejected signals with reasoning
│   └── live/                         # reserved for live-real strategy state
└── smoke_test.py                     # end-to-end sanity check
```

**What's NOT here yet:** `orchestrator/flint_bridge.py`. You'll build it in section 3.

---

## 2. Install and first-run verification

### 2.1 Prerequisites

- Python 3.11 or newer: `python --version`
- The `claude` CLI installed and authenticated to your Max subscription: run `claude --version` to confirm, and `claude /status` to see what account it's signed in as. If it's using an API key, run `claude logout` then `claude login` and sign in with your Max account.
- Make sure `ANTHROPIC_API_KEY` is not set in your shell. Check with `echo $ANTHROPIC_API_KEY` — should print blank. If it's set, unset it in this shell (`unset ANTHROPIC_API_KEY`) and remove the export from your `.zshrc` / `.bashrc` if it's there, or at least wrap Kubera usage in a subshell that unsets it.

### 2.2 Install

```bash
cd ~/code/kubera-dev/kubera
pip install -e .
pip install flask
```

This installs the `kub` command globally (well, in your Python environment) and pulls `jsonschema` and `flask`.

### 2.3 First-run in mock mode

Mock mode uses zero Max quota because it doesn't actually spawn Claude Code sessions — it simulates agent behavior with deterministic Python. Use it to verify installation and to tune promotion rules without burning through your allowance.

```bash
# Initialize the SQLite ledger
kub init

# Register a few agents (identities that will be credited with work)
kub agent register researcher_so researcher --signal-quota 50
kub agent register researcher_bob researcher --signal-quota 50
kub agent register qsd_so qsd
kub agent register tech_so tech
kub agent register qt_so qt
kub agent register risk_so risk

# Run 30 ticks of simulated activity
python -m orchestrator.scheduler --mock --interval 0 --max-ticks 30 --simulated-days-per-tick 5

# Check what happened
kub ledger stats
kub strategy list
```

You should see something like: 20-30 signals generated, 15-25 rejected, 3-5 strategies reaching `live_pending_signoff`. If any of those numbers are zero, something is wrong and you should stop here to debug — don't move forward with a broken pipeline.

### 2.4 First-run dashboard

In a second terminal:

```bash
cd ~/code/kubera-dev/kubera
python -m orchestrator.dashboard
```

Open `http://127.0.0.1:5000`. The rebuilt dashboard (Phase 1) replaces the single-file legacy dashboard. Navigate with keyboard shortcuts or click the top nav.

### 2.5 Dashboard: routes, keybindings, features

**Routes**

| Path | What you see |
|---|---|
| `/` | HOME — pipeline flow, live counts, recent events ticker, pending-signoff badge |
| `/strategies` | STRAT — all strategies; filter by stage; per-row drawer with equity & signals |
| `/paper` | PAPER — portfolio hero stats + per-strategy table; updates via SSE |
| `/live` | LIVE — empty funnel (no live_real strategies) or populated book |
| `/agents` | AGENTS — token budgets, signal quotas, 24h sparklines, in-flight sessions |
| `/log` | LOG — searchable events log with `j`/`k` row navigation |
| `/explainer` | EXPLAIN — static explainer for the pipeline (story mode deferred to Phase 2) |
| `/kiosk` | KIOSK — full-screen second-monitor display, 25-second scene rotation |
| `/signoff/<id>` | SIGNOFF — type-to-confirm ritual gate before promoting to `live_real` |

**Keyboard shortcuts** (global, works on all pages):

| Key | Action |
|---|---|
| `1` | Navigate to HOME |
| `2` | Navigate to STRAT |
| `3` | Navigate to PAPER |
| `4` | Navigate to LIVE |
| `5` | Navigate to AGENTS |
| `6` | Navigate to LOG |
| `7` | Navigate to EXPLAIN |
| `k` / `K` | Enter KIOSK mode |
| `Esc` | Dismiss open overlays / exit kiosk |
| `:` | Open command palette (full; supports approve/kill/pause/resume/halt/force-tick with target picker + history) |
| `Tab` (in palette) | Autocomplete top suggestion |
| `↑` / `↓` (in palette) | Walk command history |
| `j` / `k` | Previous/next row in LOG page |
| `←` / `→` | Manual scene advance in KIOSK |

**SSE endpoint** (`/stream/events`)

The dashboard connects to this endpoint on page load. It emits:
- `snapshot` (on connect) — JSON payload with counts, pending_signoff list, recent events
- `event` — every internal bus event (strategy stage changes, signoff, session events, etc.)
- `: heartbeat` comment lines every 15 seconds to keep proxies alive

If SSE reconnect storms appear behind a proxy (e.g. nginx with a short proxy_read_timeout), bump `HEARTBEAT_INTERVAL_SEC` in `orchestrator/routes/stream.py` and set `proxy_read_timeout 90s` in nginx config.

**Command palette** (`:` key, full in Phase 2)

The palette parses `<action> <target>` input via a structured parser:
- `approve <strategy_id>` — routes to the signoff ritual at `/signoff/<id>`.
- `kill <session_id>` / `pause <strategy_id>` / `resume <strategy_id>` — POST `/api/command`.
- `halt`, `resume-firm`, `force-tick` — no-target actions; immediate POST.

After typing the action and a space, a target picker fetches matching candidates
(promotable strategies for `approve`, running sessions for `kill`/`pause`/`resume`)
and fuzzy-matches your typed query against them. Press `Tab` to complete the top
suggestion; `ArrowUp` / `ArrowDown` walk command history (persisted in
`localStorage` under `kubera.palette.history`); `Enter` runs; `Esc` closes.

**Kiosk mode** (second-monitor setup)

Point your secondary monitor's browser at `http://localhost:5000/kiosk`. Press `K`
from any page to enter kiosk, `Esc` to return. Scenes rotate every 25 seconds:
pipeline, approvals, sessions, paper PnL, agents heartbeat, rejections, live book.

**Phase 2 interrupt rule**: a high-weight event (human signoff, kill, halt /
resume, or any `transition.stage_changed` into `live_real`) hard-cuts the
rotation to a matching breaking scene for 20 seconds, then resumes where the
rotation left off. The rotation never lands on a breaking scene during normal
cadence — they only appear via interrupt.

The `prefers-reduced-motion` media query disables the ember particle canvas
and the breaking-scene fade-in — useful for projectors or accessibility
requirements.

**Phase 2 body modes** (UI breathes with firm activity)

The `<body>` element automatically toggles one of three classes based on
event rate over the last 10 seconds:
- `body.idle` (no events for >30s) — scanlines brighten, ember dims to .35,
  the italic Playfair `#idle-tagline` fades in.
- `body.active` (default) — normal palette.
- `body.hot` (>3 events in 10s) — scanlines dim, ember lifts to .85,
  new ticker rows slide in with a 220ms reveal.

The reactive ember canvas adjusts its emission rate from f(recent events):
~0.5/sec idle, 1–8/sec active, ≥10/sec hot. Color leans cyan on
promotion-heavy bursts, magenta on rejection bursts, default cyan otherwise.

Click Approve live on a pending strategy (or navigate to `/signoff/<strategy_id>`), enter your name (this goes into the audit log), type the strategy ID to confirm, submit — watch the strategy move from `live_pending_signoff` to `live_real`.

If all of that works, installation is verified. Move to section 3.

---

## 3. Build the Flint bridge with Claude Code

This is where Kubera stops being a simulation and starts actually interfacing with Flint. The bridge is a single Python module, `orchestrator/flint_bridge.py`, that exposes four functions Kubera's scheduler will call in real mode.

### 3.1 Why use Claude Code for this and not build it here

Integration code against a real framework has too many micro-details for me to guess at. Your Claude Code session running locally can actually read Flint's source, run backtests, see what Flint's results objects look like, and iterate. That's the right tool for this job.

### 3.2 Start the integration session

```bash
cd ~/code/kubera-dev
# Make sure ANTHROPIC_API_KEY is unset — we want this billed to your Max plan
unset ANTHROPIC_API_KEY
echo $ANTHROPIC_API_KEY  # should print blank

claude
```

Point Claude Code at both repos. Its working directory should be `~/code/kubera-dev` so it can see `kubera/` and `flint/` as siblings. First thing to tell it:

> Read `kubera/FLINT_INTEGRATION_BRIEF.md` carefully. Then read `flint/` to understand its Strategy class and how backtests + paper mode get invoked. Don't write any code until you've done both. When you're ready, tell me what you found.

The brief (which I gave you separately) tells the session exactly what to build and what not to touch. It's opinionated on purpose — integration code is scope-creep-prone and I'd rather the session come back and ask than silently add features.

### 3.3 Work through the four functions

Expect the Claude Code session to go through roughly this arc:

1. **Read Flint.** It'll explore Flint's repo structure, find the base `Strategy` class, look at example strategies, find the backtest and paper entry points. Let it take its time here — 10-15 minutes of reading saves hours of wrong-turn coding.

2. **`generate_strategy_code`.** Claude Code writes the function that turns a Kubera strategy artifact into a Flint Python file. Expect it to use a template pattern. Test it by having it generate a file and verifying the file imports without error.

3. **`run_backtest`.** The function that invokes Flint's backtest and normalizes results. This one is where you'll hit the most real-world friction — Flint's results object has a specific shape, the period selection logic has edge cases, transaction costs have to be handled carefully.

4. **`start_paper` + `poll_paper_fills`.** The paper-trading hooks. Now that you've confirmed Flint has paper mode, these two functions are the integration point that makes Kubera's paper-trading stage meaningful.

5. **`deploy_live` stub.** A function that raises `NotImplementedError` with a clear message. You'll fill it in when Flint's live execution path ships.

6. **Wire into scheduler.** Modify `orchestrator/scheduler.py` to add a `real_run_tech()` function alongside `mock_run_tech()`, and to route `tick_paper_trading()` through `poll_paper_fills` when a strategy has a `venue_paper_id`. The `--mock` flag should still work after these changes.

### 3.4 When the session gets stuck

Common sticking points:

- **Flint's API isn't quite what the brief assumed.** Have Claude Code update the brief with what Flint actually exposes, then continue.
- **Backtest period leakage.** The brief is strict about not re-running on the researcher's OOS period. If Flint can't easily backtest an arbitrary range, the bridge needs to compute the right range from the signal artifact and pass it to Flint.
- **Paper mode is ephemeral.** If Flint's paper mode doesn't persist state across restarts, `poll_paper_fills` needs a fallback strategy — probably reading from Flint's database/log files rather than calling a live API.
- **Scheduler blocking during backtest.** If a Flint backtest takes 10+ minutes, the scheduler tick will block. For POC this is fine; for production you'd spawn backtests as background subprocesses and check results on subsequent ticks.

If it's genuinely stuck, come back to me with the error / sticking point and I'll help debug against the brief.

### 3.5 Verify the bridge works

Before moving to autonomous operation, sanity-check the bridge manually:

```bash
cd ~/code/kubera-dev/kubera

# Test 1: generate strategy code from a sample artifact
python -c "
from orchestrator.flint_bridge import generate_strategy_code
import json
from pathlib import Path

# Use a real artifact from a recent mock run
artifact = json.load(open('firm/strategies/$(ls firm/strategies | head -1)/strategy.json'))
path = generate_strategy_code(artifact, Path('/tmp/kubera_test'))
print(f'Generated: {path}')
import importlib.util
spec = importlib.util.spec_from_file_location('test_strat', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print('Strategy file imports successfully')
"

# Test 2: run a backtest against that generated file
python -c "
from orchestrator.flint_bridge import run_backtest
from pathlib import Path
result = run_backtest(Path('/tmp/kubera_test/strategy.py'), {'start_date': '2024-01-01', 'end_date': '2024-06-30', 'initial_capital': 100000, 'universe': ['SOL-PERP']})
print(result)
"
```

If both tests pass, the bridge is functional. Move to section 4.

---

## 4. Kick off autonomous operation

Now you run Kubera in real mode. Scheduler spawns `claude -p` subprocesses that act as researchers, QSDs, and Tech agents. This burns real Max quota.

### 4.1 Budget planning

Now that the Flint bridge ships, Tech is a deterministic Python path (`real_run_tech()` — Jinja template + in-process backtest + REST call to `flint serve`). **Tech consumes zero tokens.** Only Researcher and QSD burn Max quota.

A rough estimate: a full Researcher+QSD cycle now runs about 30-50k tokens (was 50-80k pre-bridge). QSD typically dominates because it reads every signal and writes a reasoning paragraph, whether it approves or rejects. Max 20x (~220k tokens / 5-hour window) covers 4-7 cycles per window comfortably. Max 5x (~88k / window) fits 1-2 cycles — tune `--interval` upward (1800+) and use `firm/HALT` to pause between bursts.

Check your current window usage before starting: `claude /status` in an interactive session shows remaining capacity.

### 4.2 Seed a research agenda (optional but recommended)

Without seeds, researchers pick themes randomly from a hardcoded list. For real work you want direction.

**What Flint supports:** any perpetual with a Pyth price feed — SOL, BTC, ETH, ARB, SUI, DOGE, AVAX, LINK, OP, INJ, TIA, SEI, WIF, JUP, RENDER, BNB, XRP, and more — across Hyperliquid, Drift, and CCXT-compatible exchanges (Binance, OKX, Bybit). Pyth is the canonical price source; the trade venue determines funding/volume/orderbook. Drift's API is currently offline (post-exploit); Hyperliquid is the primary trade venue for now.

**What Flint does NOT support:** US equities. `asset_class: us_equities` signals get rejected at Tech with `UnsupportedSignalError` — wasted QSD tokens. Keep the agenda to crypto perps until a QuantConnect bridge ships.

**Before seeding markets beyond SOL:** pre-populate the price store for each. `scripts/download_sol_perp_pyth.py` covers SOL only; copy it and change `MARKET = "BTC-PERP"` / `"ETH-PERP"` / etc. to add others. Without pre-seeded data the first backtest blocks the scheduler while it downloads via Pyth mid-tick.

Create `firm/research_agenda.md`:

```markdown
# Active research themes

## Crypto perps (multi-venue, multi-asset)
- Funding rate mean-reversion on SOL-PERP during volatility regimes (Hyperliquid primary)
- Funding spread arbitrage between Hyperliquid and Drift on same underlying (when Drift is back)
- BTC-PERP / ETH-PERP momentum on daily bars — longer-horizon, lower turnover
- Cross-asset momentum: use BTC-PERP returns to predict SOL-PERP next-bar direction
- Open interest divergence between venues as a directional signal
- JIT liquidity / DLOB depth patterns during high-OI events

## Not yet supported (do not seed these — Tech will reject)
- US equities (awaiting QuantConnect bridge)
```

The researcher prompt (`.claude/agents/researcher.md`) reads this file if it exists and picks a theme from it. If you don't create the file, researchers fall back to random themes — which may include equities themes that the bridge will reject at Tech time.

### 4.3 Start the scheduler in real mode

**Before you start — three prerequisites the bridge needs:**

1. **Pre-seed the candle store.** The bridge's backtest reads from `kubera/data/flint.duckdb`. Seed it once per market you plan to trade. SOL-PERP out of the box:

   ```bash
   cd ~/code/kubera-dev/kubera
   python scripts/download_sol_perp_pyth.py
   ```

   Runs in ~60s per market, writes ~21.5k hourly + ~900 daily candles (Pyth, Nov 2023 → today). Re-run anytime to top up with fresh data (upsert is idempotent). For BTC-PERP, ETH-PERP, or any other Pyth-supported perp, copy the script and swap `MARKET = "SOL-PERP"` to the target market. Seed every market your research agenda might generate signals for — an un-seeded market blocks the scheduler while the bridge downloads mid-tick.

2. **Start `flint serve` in a separate terminal.** The bridge POSTs to `http://127.0.0.1:8000/api/v1/paper/start` to kick off paper sessions:

   ```bash
   cd ~/code/kubera-dev/flint
   flint serve
   ```

   If `flint serve` is down when the scheduler tries to start a paper session, the bridge fail-softs: it files the strategy with `venue_paper_id=NULL`, logs the failure, and moves on. Those strategies will sit at `backtested` and never advance to `paper_trading` — restart `flint serve` and you'll need to manually retry (future work: auto-retry on the next tick).

3. **Confirm `ANTHROPIC_API_KEY` is unset.** Researcher/QSD `claude -p` subprocesses bill to your Max plan only when this var is absent.

**Then start the scheduler:**

```bash
cd ~/code/kubera-dev/kubera
unset ANTHROPIC_API_KEY
python -m orchestrator.scheduler --interval 600
```

On startup (non-mock), the scheduler calls `reconcile_orphan_paper_sessions()` — it lists all Flint paper sessions and kills any that Kubera doesn't recognize (leftover from a prior crashed run). You'll see `Startup orphan reconciliation: killed N sessions` in the log if any leaked.

`--interval 600` means a tick every 10 minutes. Adjust based on your quota budget and how actively you want it working. For overnight operation, 1800 (every 30 min) is reasonable. For "run for a few hours of active dev time," 300 (every 5 min) lets you see progress fast.

**In a second terminal, start the dashboard:**

```bash
cd ~/code/kubera-dev/kubera
python -m orchestrator.dashboard
```

**Persist the scheduler across reboots (optional).** On macOS, create `~/Library/LaunchAgents/dev.kubera.scheduler.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>dev.kubera.scheduler</string>
    <key>WorkingDirectory</key>
    <string>/Users/so/code/kubera-dev/kubera</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/local/bin/python</string>
        <string>-m</string>
        <string>orchestrator.scheduler</string>
        <string>--interval</string>
        <string>1800</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/Users/so/code/kubera-dev/kubera/firm/scheduler.log</string>
    <key>StandardErrorPath</key>
    <string>/Users/so/code/kubera-dev/kubera/firm/scheduler.err.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/local/bin:/usr/bin:/bin</string>
    </dict>
</dict>
</plist>
```

Load it with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.kubera.scheduler.plist`. Unload with `launchctl bootout gui/$(id -u)/dev.kubera.scheduler`. Be careful with this — scheduler running while you sleep burns quota on autopilot. Start with manual invocation for a week before daemonizing.

### 4.4 What you'll see over the first few hours

Tick 0 (startup, non-mock only): `Startup orphan reconciliation: killed N sessions` if any Flint paper sessions leaked from a prior run. Usually N=0 on a clean install.

Tick 1: queues are empty, scheduler spawns a researcher session. Claude Code subprocess reads `researcher.md`, picks a theme, generates a signal, calls `kub signal submit`. Mechanical validators either reject it (common, if the researcher didn't articulate the mechanism well) or advance it to `under_review`.

Ticks 2-5: more researcher sessions fill the queue, QSD session fires once `under_review` has material, typically rejects most signals and approves one. Then **`real_run_tech()` fires** — not a `claude -p` subprocess anymore, just deterministic Python. For each approved signal it (a) builds a merged artifact, (b) renders a Flint strategy via `generate_strategy_code`, (c) runs the in-process backtest against Pyth candles (typically **1-10 seconds**, not minutes — the LLM is no longer in this path), (d) POSTs to `flint serve` to start a paper session, (e) writes the strategy row with `venue_paper_id` populated, (f) marks the signal as `in_implementation`.

Three failure modes to expect here:
- **`UnsupportedSignalError` (equities)**: signal was `us_equities`. Signal gets marked `rejected` in the ledger, logged in `sessions.notes`. Tighten §4.2 to avoid wasting QSD cycles.
- **`UnsupportedSignalError` (formula)**: formula didn't match z-score/momentum/RSI. Same handling; grow the template set in `flint_bridge.py` if a pattern shows up repeatedly.
- **RuntimeError from `start_paper`**: `flint serve` is down. Strategy is filed with `venue_paper_id=NULL` and logged. Restart `flint serve` to unstick.

Ticks 6-20: auto-promoter advances strategies through stages. Paper fills flow from Flint's `paper_trades` table into Kubera's `paper_fills` (via `_real_tick_paper_trading` polling with the `last_paper_poll_ts` cursor). Dashboard paper PnL chart starts showing real shape. The `venue_paper_id` column now has real Flint session IDs you can cross-reference with `GET /api/v1/paper/sessions`.

First 48 hours: probably 1-2 strategies reach `live_pending_signoff`. You review and manually approve (or don't).

### 4.5 Read every rejection reason for the first week

The single most valuable thing you can do early is read the rejection log on the dashboard daily. The rejection reasoning reveals whether your QSD prompt is calibrated correctly — if you're seeing a lot of "insufficient_economic_hypothesis" rejections, the researcher prompt may be too lax (or researchers are generating genuinely bad ideas and QSD is correctly filtering them out). If you're seeing very few rejections, QSD is probably too lenient and needs stricter prompting.

**There are now two rejection surfaces to watch, not one:**
1. **`rejections` table** — QSD's judgmental rejections with reasoning paragraphs. This is the dashboard's rejection log.
2. **Bridge-level rejections** — `real_run_tech` marks signals as `rejected` without writing to `rejections` when the bridge can't handle them (equities, unclassifiable formulas). These show up only as signal-status transitions + a line in the scheduler log / `sessions.notes`. Check:

   ```bash
   sqlite3 firm/ledger.db "SELECT signal_id, notes FROM sessions WHERE role = 'tech' AND notes LIKE '%unsupported%' OR notes LIKE '%UnsupportedSignalError%' ORDER BY started_at DESC LIMIT 10"
   ```

   A cluster of these means the researcher agenda is drifting into unsupported territory — tighten §4.2's agenda.

Rebalancing agent prompts is part of running the firm, not a one-time setup step.

---

## 5. Monitor performance over time

You've got three time horizons of monitoring, and each one has different priorities.

### 5.1 Real-time (continuous, dashboard always open)

This is the "is it working right now" view. You care about:

- **Session exit codes non-zero.** Something is crashing. Open `firm/scheduler.log` and investigate.
- **Pipeline stuck.** Counts not changing for hours. Either `firm/HALT` exists unexpectedly, scheduler crashed, or budgets are blown. Check `kub agent list` for deactivated agents.
- **Rejection rate abnormal.** If suddenly 100% of signals are being rejected, something upstream (data source, schema) broke. If 0%, QSD prompt may have regressed.

### 5.2 Daily (5-10 min glance)

- **Pending signoff queue.** Are strategies sitting unreviewed? You're the bottleneck now.
- **Paper PnL trajectory.** Flat or trending negative with strategies still being auto-promoted suggests promotion rules are too lenient.
- **Token burn.** `kub ledger stats` shows tokens by role. Extrapolate to check you're not about to blow through your Max window.

### 5.3 Weekly (30-60 min review)

This is where the real learning happens. Open the dashboard, then in a terminal:

```bash
# Rejection patterns
sqlite3 firm/ledger.db "SELECT category, COUNT(*) as c FROM rejections WHERE rejected_at > date('now', '-7 days') GROUP BY category ORDER BY c DESC"

# Researcher performance: how often do their signals pass QSD?
sqlite3 firm/ledger.db "
SELECT s.researcher_id,
       COUNT(*) as submitted,
       SUM(CASE WHEN s.status IN ('approved', 'in_implementation') THEN 1 ELSE 0 END) as approved,
       ROUND(100.0 * SUM(CASE WHEN s.status IN ('approved', 'in_implementation') THEN 1 ELSE 0 END) / COUNT(*), 1) as pct
FROM signals s GROUP BY s.researcher_id"

# Live strategies' paper vs live Sharpe gap (alpha decay indicator)
sqlite3 firm/ledger.db "
SELECT strategy_id, oos_sharpe, paper_sharpe,
       (oos_sharpe - COALESCE(paper_sharpe, 0)) as decay_gap
FROM strategies WHERE stage IN ('live_simulated', 'live_real', 'live_pending_signoff')
ORDER BY decay_gap DESC"
```

Questions to answer in the review:

1. Are any categories of rejection dominating? If yes, tune the relevant agent prompt or the upstream researcher themes.
2. Is the decay gap widening on live strategies? That's alpha decay in action — consider pausing the worst offenders and writing a post-mortem to feed back into researcher prompts.
3. Are live_pending_signoff strategies piling up? Either you're being too conservative (tune promotion rules stricter so fewer reach you), or the pipeline is working and you need to review more often.
4. Are researchers converging on the same themes? The research_agenda.md rotation may need updating.

### 5.4 Long-term (monthly at minimum)

Kubera's real value is the rejection log. After a few months of operation, the rejections are a map of what doesn't work in your universe — that's genuinely rare research material. Export it:

```bash
sqlite3 firm/ledger.db "SELECT * FROM rejections" -csv > ~/kubera_rejections_$(date +%Y%m).csv
```

Read the categories and reasoning over a coffee. Patterns emerge that would be hard to see day-to-day.

---

## 6. When things go wrong

### 6.1 The kill switch

```bash
touch firm/HALT
```

Scheduler stops dispatching new sessions at the next tick. Currently-running sessions complete. Strategies in paper/live continue unmolested. Remove with `rm firm/HALT`.

### 6.2 A specific strategy is misbehaving

```bash
# Pause it (keeps positions, stops new trades)
sqlite3 firm/ledger.db "UPDATE strategies SET stage = 'paused' WHERE strategy_id = 'strat_XYZ'"
sqlite3 firm/ledger.db "INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning) VALUES ('strategy', 'strat_XYZ', 'live_real', 'paused', 'human:so', datetime('now'), 'Manual pause: reason here')"

# Kill it (closes positions — do this via the Flint bridge eventually, not raw SQL)
# For now, pause and then go into Flint to flatten positions manually
```

### 6.3 An agent is producing garbage

Deactivate it so the scheduler stops spawning sessions as it:

```bash
sqlite3 firm/ledger.db "UPDATE agents SET active = 0 WHERE agent_id = 'researcher_bob'"
```

Revive later with `active = 1` once you've diagnosed the issue (usually a prompt regression or a bad research theme).

### 6.4 Scheduler crashed

Check `firm/scheduler.err.log`. Common causes: Flint bridge raising, disk full, Python environment broken by a pip install elsewhere. Restart:

```bash
cd ~/code/kubera-dev/kubera
unset ANTHROPIC_API_KEY
python -m orchestrator.scheduler --interval 600
```

The scheduler is stateless between ticks; restarts are safe. On startup it'll resume by reading the ledger and figuring out what's pending.

### 6.5 You're out of Max quota mid-cycle

A session will fail partway through with an auth error. The scheduler records the failure in the sessions table but doesn't give up — it'll keep trying next tick. Set `firm/HALT` until your window resets, or adjust `--interval` upward to bleed fewer tokens per day.

### 6.6 The ledger got corrupted (very rare, but)

The SQLite file lives at `firm/ledger.db`. It's just a file. Back it up before major experiments:

```bash
cp firm/ledger.db firm/ledger.db.backup-$(date +%Y%m%d)
```

If corrupted, restore from backup. You lose work since the backup; everything on the filesystem (`firm/signals/`, `firm/strategies/`) is unharmed.

---

## 7. Growing beyond the POC

Things that are deliberately not in this version and that you'd want to add as you get more serious:

**QuantConnect bridge** — the Flint integration handles Solana perps. For your TTG fund's equities work, you'd add a second bridge following the same four-function pattern. Section 3's brief is a direct template for what to ask Claude Code to build.

**QT and Risk agents in the dispatch loop.** The agent definitions exist (`.claude/agents/qt.md`, `risk.md`) but the scheduler doesn't spawn them yet. Adding this is ~80 lines of scheduler code — copy the researcher/QSD/Tech dispatch pattern in `scheduler.py`'s `tick()` function.

**Research agenda rotation.** Right now researchers can read `firm/research_agenda.md` but nothing rotates themes over time. A weekly cron that updates the agenda based on recent rejections and live performance would close that loop.

**Real live execution.** When Flint ships its live path, fill in `flint_bridge.py`'s `deploy_live()` stub. The human signoff gate stays where it is.

**Correlation and portfolio monitoring.** The Risk agent prompt exists but it assumes you can compute pairwise correlations from paper fills. For real portfolio analysis you'd want position snapshots per venue, not just fills. That's a schema addition (`positions_snapshots` table) plus scheduler logic to populate it.

**Alerting.** Currently you have to check the dashboard to know something's wrong. Adding webhook notifications for critical events (strategy crashed, paper PnL below threshold, Max quota near limit) is maybe a half-day of work against the `transitions` table.

---

## Appendix: command cheatsheet

```bash
# Setup
kub init
kub agent register <id> <role> [--signal-quota N] [--token-budget N]
kub agent list

# Signals
kub signal list [--status STATUS]
kub signal show <signal_id>
kub signal approve <signal_id> --qsd-id <id> --reasoning "..."
kub signal reject <signal_id> --rejected-by <id> --category CAT --reasoning "..."

# Strategies
kub strategy list [--stage STAGE]
kub strategy show <strategy_id>

# The one action only humans can take
kub human-approve-live <strategy_id> --name "So" --notes "..."

# Ledger
kub ledger stats
kub ledger transitions [--since ISO] [--limit N]

# Scheduler
python -m orchestrator.scheduler --mock                        # simulated, no claude calls
python -m orchestrator.scheduler --mock --max-ticks 30         # bounded run for testing
python -m orchestrator.scheduler --interval 600                # real mode, 10-min tick

# Dashboard
python -m orchestrator.dashboard                               # localhost:5000

# Kill switch
touch firm/HALT                                                # pause scheduler
rm firm/HALT                                                   # resume
```

---

Start with section 2. Don't skip to autonomous operation until you've watched a full mock-mode cycle on the dashboard and confirmed the pipeline behaves. The hour you spend in mock mode saves days of debugging in real mode.
