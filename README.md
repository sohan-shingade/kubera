<p align="center">
  <img src="https://img.shields.io/badge/python-3.11+-blue?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
  <img src="https://img.shields.io/badge/agents-Claude_Code-orange?logo=anthropic" alt="Claude Code">
  <img src="https://img.shields.io/badge/exchange-Hyperliquid-purple" alt="Hyperliquid">
  <img src="https://img.shields.io/badge/data-Pyth_Network-violet" alt="Pyth Network">
  <img src="https://img.shields.io/badge/status-active_development-brightgreen" alt="Active Development">
</p>

<h1 align="center">Kubera</h1>

<p align="center">
  <strong>An autonomous multi-agent quant research firm powered by Claude Code</strong>
</p>

<p align="center">
  Researchers generate signals. Reviewers filter. Tech backtests via <a href="https://github.com/sohan-shingade/flint">Flint</a>. Strategies auto-promote through paper trading to live.<br>
  The only human gate: real capital deployment.
</p>

---

## How It Works

Kubera is an autonomous research pipeline that runs as a background daemon. It spawns Claude Code sessions as specialized agents — researchers, reviewers, and technicians — that collaborate through a shared ledger to discover, validate, and deploy quantitative trading strategies on crypto perpetuals.

```
                    ┌─────────────┐
                    │  Scheduler  │  ← daemon, ticks every 30 min
                    │  (Python)   │
                    └──────┬──────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
      ┌──────────┐  ┌──────────┐  ┌──────────┐
      │Researcher│  │ Reviewer │  │   Tech   │
      │claude -p │  │claude -p │  │ (Python) │
      └────┬─────┘  └────┬─────┘  └────┬─────┘
           │              │             │
           ▼              ▼             ▼
    Generate signal  Gate signals   Backtest via Flint
    + strategy.py    (4 gates)      Walk-forward validation
    + prelim stats   Reproducibility Paper trading start
                     check
              ┌────────────┴────────────┐
              ▼                         ▼
      ┌──────────────┐         ┌──────────────┐
      │Auto-Promoter │         │   Ledger     │
      │(deterministic)│         │  (SQLite)    │
      └──────┬───────┘         └──────────────┘
             │
    paper_trading → live_simulated → live_pending_signoff
             │
             ▼
    ┌─────────────────┐
    │  HUMAN SIGNOFF  │  ← the only manual gate
    │  (dashboard UI) │
    └─────────────────┘
```

### The Pipeline

| Stage | Who | How |
|-------|-----|-----|
| **Signal Generation** | Researcher agent (Claude Code) | Reads research agenda, writes `strategy.py` (real Flint code), runs preliminary backtest, submits via `kub signal submit` |
| **Review** | Reviewer agent (Claude Code) | 4 gates: economic hypothesis rigor, prelim reproducibility (re-runs the backtest), implementation faithfulness, methodology hygiene |
| **Backtest** | Tech (deterministic Python) | Full-window backtest via Flint bridge, 3-fold walk-forward validation, risk-free rate adjustment |
| **Paper Trading** | Auto-promoter + Flint | Starts real paper session on Flint, polls fills, computes paper Sharpe |
| **Live Simulated** | Auto-promoter | 14+ days paper, paper Sharpe > 0.8 |
| **Live Pending Signoff** | Auto-promoter | 30+ days, paper Sharpe > 1.0 |
| **Live Real** | **Human only** | Dashboard button, requires manual review |

### Key Design Decisions

- **Researchers write real code, not pseudocode.** Each signal includes a working `strategy.py` that the reviewer re-runs. No gap between "what was proposed" and "what was tested."
- **Tech is zero-token.** Backtests run as deterministic Python through the Flint bridge — no LLM in the loop. Cost scales with researcher + reviewer sessions only.
- **Walk-forward replaces proxies.** Real N-fold walk-forward validation, not `oos_sharpe * 0.5`.
- **Risk-free rate adjustment.** OOS Sharpe subtracts the risk-free rate so long-biased strategies can't coast on rate income.

## Quick Start

### Prerequisites

- Python 3.11+
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) installed and authenticated via Max subscription
- [Flint](https://github.com/sohan-shingade/flint) cloned as a sibling directory

### Directory Layout

```
kubera-dev/
├── kubera/         # this repo
├── flint/          # github.com/sohan-shingade/flint
└── galea/          # (optional) observability UI
```

### Install

```bash
cd kubera
pip install -e .
pip install flask
```

### Mock Mode (no Claude calls, no quota)

```bash
kub init
kub agent register researcher_so researcher --signal-quota 50
kub agent register researcher_bob researcher --signal-quota 50
kub agent register qsd_so qsd
kub agent register tech_so tech

# Run 30 simulated ticks
python -m orchestrator.scheduler --mock --interval 0 --max-ticks 30 --simulated-days-per-tick 5

# Check results
kub ledger stats
kub strategy list
```

### Real Mode (spawns Claude Code sessions)

```bash
# 1. Seed market data
python scripts/download_sol_perp_pyth.py

# 2. Start Flint paper trading server
cd ../flint && flint serve

# 3. Start the scheduler (30-min ticks)
cd ../kubera
unset ANTHROPIC_API_KEY  # forces Max plan billing
python -m orchestrator.scheduler --interval 1800

# 4. Dashboard
python -m orchestrator.dashboard
# open http://127.0.0.1:5000
```

### Kill Switch

```bash
touch firm/HALT     # scheduler skips ticks
rm firm/HALT        # resume
```

## Architecture

### Core Modules

| Module | Lines | Purpose |
|--------|-------|---------|
| `orchestrator/scheduler.py` | 1,750 | Daemon loop, agent dispatch, parallel researcher fan-out, paper trading polling |
| `orchestrator/flint_bridge.py` | 830 | Flint integration: code generation, backtest, walk-forward, paper session management |
| `orchestrator/galea_bridge.py` | 530 | Observability: emits trace events to [Galea](https://github.com/sohan-shingade/galea) for agent workflow investigation |
| `orchestrator/ledger.py` | 430 | SQLite schema, promotion rules, migrations |
| `orchestrator/validators.py` | 280 | Mechanical signal filters (schema, vagueness, bias, capacity) |
| `orchestrator/dashboard.py` | 1,970 | Flask web UI: pipeline view, strategy table, paper PnL, rejection log |
| `orchestrator/cli.py` | 280 | `kub` CLI entry point |

### Agent Prompts

| Agent | Prompt | Role |
|-------|--------|------|
| Researcher | `.claude/agents/researcher_flint.md` | Generate signals with working Flint strategy code + preliminary backtest |
| Reviewer | `.claude/agents/reviewer_flint.md` | 4-gate review: hypothesis, reproducibility, implementation, methodology |

### Ledger Schema

The SQLite ledger (`firm/ledger.db`) tracks:

- **signals** — researcher submissions with full payload, status lifecycle
- **strategies** — backtested strategies with OOS/walk-forward Sharpe, paper trading state
- **sessions** — every Claude Code session (start, end, tokens, exit code)
- **rejections** — categorized rejection log with reasoning
- **transitions** — full audit trail of every state change
- **promotion_rules** — configurable thresholds (tune via SQL, not code)
- **paper_fills** — fill-by-fill paper trading record with `is_mock` flag
- **token_usage** — daily per-agent token consumption

### Promotion Rules

Promotion thresholds live in the database, not in code:

```sql
-- View current rules
SELECT * FROM promotion_rules;

-- Tune a threshold
UPDATE promotion_rules SET min_oos_sharpe = 1.2 WHERE rule_id = 'bt_to_paper';
```

## Observability (Galea Integration)

Kubera integrates with [Galea](https://github.com/sohan-shingade/galea) for agent workflow investigation. Every scheduler tick emits trace events:

- **Scheduler lifecycle** — tick start/complete with summary
- **Agent sessions** — researcher/reviewer/tech start/complete with tokens, exit code
- **Researcher output** — signal_id, hypothesis claim, OOS Sharpe, formula
- **Reviewer decisions** — approved/rejected with category and reasoning
- **Tech results** — strategy_id, backtest Sharpe, walk-forward, paper session status
- **Promotions** — stage transitions with rule_id

The Galea UI shows an observed graph of agent handoffs and lets you investigate individual workflow runs.

```bash
# Start Galea (optional)
cd ../galea/apps/api && python -m uvicorn app.main:app --port 4600
cd ../galea/apps/web && NEXT_PUBLIC_GALEA_API_URL=http://localhost:4600 npx next dev -p 3456

# Scheduler auto-connects when GALEA_ENDPOINT is set
GALEA_ENDPOINT=http://localhost:4600 python -m orchestrator.scheduler --interval 1800
```

## Operations

See [`RUNBOOK.md`](RUNBOOK.md) for:

- Daily / weekly / monthly operational rituals
- Health signals and alert thresholds
- Incident playbook (6 scenarios)
- Post-mortem template
- Known failure modes (14 documented, most fixed)
- SQL cheatsheet for common queries

See [`OPERATORS_GUIDE.md`](OPERATORS_GUIDE.md) for:

- First-time setup walkthrough
- Flint bridge construction
- Real-mode launch checklist
- Budget planning
- Research agenda seeding

See [`LAUNCH_PLAN.md`](LAUNCH_PLAN.md) for:

- Phased rollout from mock to live
- Stage gates between phases

## CLI Reference

```bash
# Setup
kub init                                    # Initialize ledger
kub agent register <id> <role>              # Register an agent
kub agent list                              # List agents

# Signals
kub signal list [--status STATUS]           # List signals
kub signal show <signal_id>                 # Show signal details

# Strategies
kub strategy list [--stage STAGE]           # List strategies
kub strategy show <strategy_id>             # Show strategy details

# The one human-only action
kub human-approve-live <strategy_id> --name "You" --notes "..."

# Ledger
kub ledger stats                            # Firm-wide statistics
kub ledger transitions                      # Audit trail

# Scheduler
python -m orchestrator.scheduler --mock                    # mock mode
python -m orchestrator.scheduler --interval 1800           # real mode, 30-min ticks
python -m orchestrator.scheduler --mock --max-ticks 30     # bounded mock run

# Dashboard
python -m orchestrator.dashboard                           # localhost:5000
```

## Markets Supported

Kubera's Flint bridge supports any perpetual with a Pyth price feed:

| Market | Status | Data Source |
|--------|--------|-------------|
| SOL-PERP | Active | Pyth + Hyperliquid |
| BTC-PERP | Active | Pyth + Hyperliquid |
| ETH-PERP | Active | Pyth + Hyperliquid |
| ARB, SUI, DOGE, AVAX, LINK, OP, INJ, TIA, SEI, WIF, JUP, RENDER, BNB, XRP | Supported | Pyth + Hyperliquid |

Pre-seed data for each market before running:
```bash
python scripts/download_sol_perp_pyth.py  # ~60s per market
```

## Testing

```bash
# All tests (mocked, no network)
pytest tests/ -v

# Specific test files
pytest tests/test_flint_bridge.py -v
pytest tests/test_scheduler.py -v
pytest tests/test_validators.py -v

# Smoke test (end-to-end mock pipeline)
python smoke_test.py
```

## Known Failure Modes

Documented in [`RUNBOOK.md` Section 9](RUNBOOK.md#9-known-failure-modes):

| # | Issue | Status |
|---|-------|--------|
| 9.3 | Mock-mode strategies contaminating real dashboards | Fixed |
| 9.6 | Backtest Sharpe anomalously high for recent strategies | Fixed |
| 9.7 | Walk-forward proxy inflates auto-promotions | Retired (real walk-forward) |
| 9.9 | Scheduler silently no-ops when role unstaffed | Fixed |
| 9.10 | Surface-keyword classifier mis-routes formulas | Partially fixed |
| 9.11 | Bridge vs flint serve DuckDB lock conflict | Fixed |
| 9.12 | Paper sessions spun up for sub-threshold backtests | Fixed |
| 9.13 | oos_sharpe was Information Ratio, not true Sharpe | Fixed |
| 9.14 | Tech window too narrow + walk-forward proxy | Fixed |

## Project Structure

```
kubera/
├── .claude/agents/              # Agent role prompts
│   ├── researcher_flint.md      # Researcher: signal + strategy.py generation
│   └── reviewer_flint.md        # Reviewer: 4-gate quality filter
├── orchestrator/                # Core Python
│   ├── __init__.py              # submit_signal, state transitions
│   ├── cli.py                   # `kub` CLI
│   ├── ledger.py                # SQLite schema + migrations
│   ├── validators.py            # Mechanical signal filters
│   ├── scheduler.py             # Autonomous tick loop
│   ├── flint_bridge.py          # Flint integration (backtest, paper, walk-forward)
│   ├── galea_bridge.py          # Galea observability integration
│   ├── dashboard.py             # Flask web UI
│   └── strategy_config.py       # YAML-driven venue/risk/paper config
├── schemas/                     # JSON schemas
│   ├── signal.schema.json
│   ├── strategy.schema.json
│   └── rejection.schema.json
├── scripts/                     # Data download + recovery utilities
├── tests/                       # 15 test files, ~4k lines
├── firm/                        # Runtime artifacts (gitignored)
│   ├── ledger.db                # SQLite ledger
│   ├── signals/                 # Signal artifacts
│   ├── strategies/              # Strategy artifacts
│   ├── research_agenda.md       # Active research themes
│   └── strategy_config.yaml     # Venue/risk/paper config
├── CLAUDE.md                    # System overview + bug loop discipline
├── RUNBOOK.md                   # Operational runbook
├── OPERATORS_GUIDE.md           # Setup + first-run guide
├── LAUNCH_PLAN.md               # Phased rollout plan
└── smoke_test.py                # End-to-end sanity check
```

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for guidelines.

The bug loop discipline is mandatory for all fixes — see [`CLAUDE.md`](CLAUDE.md) for the full protocol.

## License

[MIT](LICENSE)

---

<p align="center">
  Built with <a href="https://www.anthropic.com/claude-code">Claude Code</a> and <a href="https://github.com/sohan-shingade/flint">Flint</a>
</p>
