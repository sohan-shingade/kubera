# 05 — Platform Firms

## What makes a "firm" a firm

A **firm** is the full self-contained unit required to take an alpha idea from conception to live capital on ONE trading platform. Every firm has:

1. **A research agenda** — the theme priorities for this week/month (`firm/<platform>/research_agenda.md`)
2. **A platform binding** — exactly one underlying trading framework (Flint, QuantConnect, etc.)
3. **A data store** — `data/<platform>.duckdb` (or equivalent); platform-scoped, not shared
4. **An agent roster** — typed `(role, platform)`; see [02-org-structure.md](./02-org-structure.md)
5. **A promotion rules config** — stage-gate thresholds in the `promotion_rules` table, scoped by `platform`
6. **A risk policy** — `firm/<platform>/risk_policy.yaml` with limits (gross/net, per-market, per-venue)
7. **A dedicated live executor** (once live) — a separate Python service per firm, with its own signing keys

Everything else (the scheduler loop, the ledger, HALT file, CIO dashboard) is the *holding company*, shared.

## The Flint firm today

**Platform:** Flint (local-first crypto perp backtesting + paper trading). Repository at `/Users/sohan/Documents/kubera_dev/flint`.

**Asset class:** Crypto perpetual futures. Currently SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid. Expandable to any Pyth-priced perp on any Flint-supported venue (Drift, Hyperliquid, CCXT-wrapped CEXes, Jupiter Perps).

**Data store:** `data/flint.duckdb`. Pre-cached 2023-11 → today for 3 markets × hourly candles + hourly funding. ~16MB.

**Platform primitives (what researchers write strategies against):**
- `flint.strategy.base.Strategy` — the base class, must implement `on_candle(candle, history, ctx)`
- `ctx.get_candles(market, lookback)` — multi-market bar history
- `ctx.get_funding_rates(market, lookback)` — per-market funding history as `[(ts, rate), ...]`
- `ctx.get_funding_by_venue(market, lookback)` — cross-venue funding for the market
- `ctx.market_order(market, side, size)`, `ctx.limit_order(...)`, `ctx.close_position(market)`
- `ctx.positions`, `ctx.account.cash`, `ctx.account.equity`
- `Signal.BUY / SELL / HOLD` — v1 API, still supported

**Platform tools (what agents interface with):**
- `flint_bridge.run_backtest(strategy_path, config)` — runs Flint BacktestEngine, returns Kubera-shaped metrics
- `flint_bridge.start_paper(strategy_path, paper_config)` — spawns a session on flint serve, returns session_id
- `flint_bridge.poll_paper_fills(session_id, since)` — reads fills from Flint's DuckDB
- `flint_bridge.poll_live_fills(session_id, since)` — same for live, once live_executor exists

**Paper-trading engine:** `flint serve` FastAPI process. Launched by infra_flint, shared across all Flint-firm strategies. One session per strategy.

**Live-trading engine:** Not yet implemented (`flint_bridge.deploy_live` raises NotImplementedError). Planned as a separate `live_executor_flint` service once the firm has promoted its first strategy to `live_pending_signoff`.

**Venues (as of 2026-04-21):**
- Hyperliquid — primary, funding + OHLC via Pyth
- Drift — currently offline post-exploit
- CCXT-wrapped (Binance/OKX/Bybit) — available for data, no execution paper path yet

**Agent roster (initial):**
- `researcher_flint_alice`, `researcher_flint_bob` — 2 researchers, daily_signal_quota=50 each
- `qsd_flint` — 1 QSD (qt responsibilities folded in for now)
- `risk_flint` — 1 risk (optional in phase 3; mandatory once promoting to paper)
- `tech_flint` — 1 tech
- `infra_flint` — 1 infra (lightweight; mostly health checks)
- `ops_flint` — 1 ops (becomes critical once paper)
- `reconciler_flint` — 1 reconciler (starts running once first strategy in paper)
- `attributor_flint` — 1 attributor (starts reporting weekly once first live strategy)

---

## Template for adding a new firm (e.g., QuantConnect)

Follow this recipe to stand up a second firm without modifying Flint-firm code:

### Step 1. Platform binding

- Install the platform's SDK / CLI in the Kubera Python environment
- Identify the platform's equivalent of Flint's four bridge functions:
  - `run_backtest` → how do you run a backtest without interactive UI?
  - `start_paper` → how do you deploy to the platform's paper environment?
  - `poll_paper_fills` → how do you read fills programmatically?
  - `poll_live_fills` → same, live
- Write a `orchestrator/<platform>_bridge.py` with those four functions + any helpers

### Step 2. Data store

- Create `data/<platform>.duckdb` (or use the platform's native data store if it's already local)
- Write download scripts (analogous to `scripts/download_sol_perp_pyth.py`) for each data source
- Document in `docs/architecture/05b-<platform>-data.md`

### Step 3. Strategy primitives doc

- Write `.claude/agents/researcher_<platform>.md` — the dialect guide for researchers. What does `on_candle` look like? What are the ctx methods? What are the idiomatic patterns? What data is available on this platform that Flint doesn't have?

### Step 4. Ledger migration

- Run a migration that adds new promotion_rules rows for this platform with appropriate thresholds
- Add a `firm/<platform>/` directory with `research_agenda.md`, `risk_policy.yaml`

### Step 5. Agent registration

```bash
kub agent register researcher_<platform>_alice researcher --platform <platform> --signal-quota 50
kub agent register qsd_<platform> qsd --platform <platform>
kub agent register tech_<platform> tech --platform <platform>
# ... etc
```

(Note: `--platform` flag doesn't exist yet in `kub`; part of migration — see [08-migration.md](./08-migration.md).)

### Step 6. Scheduler dispatch

The scheduler's tick loop iterates over platforms. For each platform, it dispatches the full pipeline (research → qsd → tech → auto-promoter → ...) scoped to that platform's queues. The scheduler code is *platform-agnostic*; it uses `platform` as a filter on every query.

### Step 7. Risk policy

Set the firm's limits in `firm/<platform>/risk_policy.yaml`. Critical ones:
- `max_gross_exposure_firm`
- `max_position_pct_nav_per_strategy`
- `max_correlation_to_live_book`
- Kill conditions specific to the platform (e.g., for US equities: halt on PDT-limit breach; for crypto: halt on venue disconnect > N minutes)

### Step 8. Verification run

Before enabling live promotion for the new firm, require:
- At least 5 strategies through the full mock-mode pipeline
- At least 1 strategy in paper for 14+ days with reconciler drift < 0.3 Sharpe
- Risk policy reviewed + signed off by CIO

---

## What's shared between firms, explicitly

**Shared:**
- `firm/ledger.db` — single append-only source of truth for everything
- `orchestrator/scheduler.py` — the tick loop and agent dispatch logic
- `orchestrator/dashboard.py` — the CIO's view into all firms
- `firm/HALT` — kills ALL firms at once
- `firm/HALT_<platform>` — kills one firm only
- Agent token budget enforcement (shared Max plan, per-firm sub-budgets)

**NOT shared:**
- Data stores
- Strategy artifacts (each firm's strategies live under `firm/strategies/<platform>/`)
- Research agendas
- Risk policies
- Promotion rule thresholds (each firm can tune its own)
- Live execution credentials (each firm has its own signing keys)

**Shared but scoped queries:**
- Every ledger query must include `WHERE platform=?`. No query should return rows from multiple firms except the CIO dashboard's aggregate view.

---

## When should you add a new firm?

Cost of adding a firm: maybe 2-4 weeks of engineering for a seasoned quant dev, more for a first-time integration with a new platform's SDK.

Benefit: access to an entire asset class / data universe / execution venue.

**Add a new firm when all three are true:**
1. The existing firms have ≥3 live_real strategies each (so you're not premature)
2. You have concrete alpha hypotheses that require the new platform's data (not "it would be nice")
3. The holding company has operational capacity to monitor another firm

**Do NOT add a firm just to diversify** — a firm needs research velocity to produce useful alpha, and spreading thin kills velocity.

## Firms Kubera might eventually operate

Ordered by realism for a small operator:

| Firm | Platform | Asset class | Why / why not |
|---|---|---|---|
| **Flint** | Flint | Crypto perps | **Building now.** Local-first, free data, 24/7 markets, low complexity. |
| **QuantConnect** | QC LEAN | US equities | **Next.** Battle-tested platform, broad data library, but paper + live require QC subscription. |
| **Interactive Brokers** | IB + ib_insync | Multi-asset | Complex setup. Wait until QC firm is proven. |
| **Backtrader + CCXT** | Local | Crypto spot + options | Spot has different mechanics than perps; a second crypto firm isn't strictly needed. |
| **Zipline / Alpaca** | Local + Alpaca | US equities | Alternative to QC if subscription doesn't fit. Less mature data library. |
| **Nautilus Trader** | Self-hosted | Multi-venue | High-performance, event-driven. Consider if latency starts to matter. |
| **Hummingbot** | Local | Crypto market-making | Different discipline (market making). Separate firm. Out of scope until much later. |

**Don't try to run all of these. Pick the next one intentionally.**
