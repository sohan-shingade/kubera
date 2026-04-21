# 03 — Mapping Dama's Quant-Firm Taxonomy onto Kubera

Max Dama's ["Quantitative Trading Summary" (2017)](https://blog.headlandstech.com/2017/08/03/quantitative-trading-summary/) describes the organizational framework that most quant firms converge on: three primary divisions (Strategy Research, Core Development, Operations & Support) plus auxiliary departments (Infrastructure, Compliance, Management). This doc maps those roles onto Kubera's agent lineup, directly cites Dama's language where applicable, and notes where Kubera deviates on purpose.

## The three core divisions

| Dama's division | Kubera's equivalent | Notes |
|---|---|---|
| **Strategy Research** | `researcher_flint_*`, `feature_flint`, `qsd_flint`, `qt_flint` | Dama bundles "strategy" with "research"; Kubera splits so that a strict judgment gate (QSD) reviews the work of multiple researchers — prevents each researcher from grading their own exam. |
| **Core Development** | `tech_flint`, `infra_flint` | Dama lists "market data parser, order gateway, monitoring GUI, data capture, startup scripts, graphing" under Core Dev. In Kubera, Flint itself provides the data parser + order gateway + fill models. `tech_flint` runs the backtest and files artifacts; `infra_flint` watches data health. |
| **Operations & Support** | `ops_flint`, `auto-promoter`, `reconciler_flint`, `attributor_flint` | Dama calls out "monitor strategies and risk intraday and overnight" — that's `ops_flint`. "Production reconciliation" is explicitly a responsibility; Kubera carves that into `reconciler_flint`. |

## Direct citation map

**Dama on research's real day-to-day:**
> "Most people who are new to the industry think that researchers primarily work on new signal development… the most important skills for success are actually very close attention to detail, hard work, and trading intuition."

→ `qsd_flint`'s rejection categories directly enforce "attention to detail" — multiple-testing bookkeeping, OOS-gap verification, prelim-reproducibility. The original template-bridge design let researchers get away with sloppy work because the bridge re-rendered everything anyway. With direct-code submission + QSD's new `prelim_not_reproducible` rejection, the detail-oriented work Dama describes becomes the researcher's actual job.

**Dama on research's functions:**
> "figure out the optimal settings for everything, or figure out automated ways of optimizing them"
> "verify algorithm performance matches historical expectations"
> "backtesting simulation on historical data"

→ Parameter optimization is currently left to individual researchers (the Strategy class carries its own defaults). This is fine at Kubera scale. When a firm has 10+ live strategies, split into an explicit `optimizer_flint` role that runs walk-forward parameter sweeps — today, the bridge's walk-forward proxy (oos × 0.5) stands in.
→ Reconciliation is `reconciler_flint`'s job.
→ Backtesting is `tech_flint`'s mechanical execution of the researcher's `strategy.py`.

**Dama on core development:**
> "Market data parser (normalizes exchange protocols)"
> "Order gateway (converts internal formats to exchange protocols)"

→ In Kubera, Flint is the market-data parser and order-gateway. The `tech_flint` agent doesn't implement these — it configures them for the firm's specific strategy (fee models, fill models, venue selection).

**Dama's information flow:**
> Market Data → Strategy → Orders → Monitoring → Reconciliation

→ Directly mirrored in Kubera's pipeline (see [04-pipeline.md](./04-pipeline.md)):
`data/flint.duckdb` → researcher's `strategy.py` → `ctx.market_order(...)` (via bridge's run_backtest or start_paper) → `poll_paper_fills` / `ops_flint` → `reconciler_flint` comparing fills to expected equity curve.

**Dama's strategy types (three sustainable categories):**
- **Arbitrage** — "scale, speed, queue position advantages"
- **Market Taking** — "exploit price changes; pay spread crossing costs"
- **Market Making** — "profit from bid-ask spread; compensated for inventory risk"

→ Kubera's current strategies are all **Market Taking** (directional or mean-reversion, crossing the spread). The research agenda should eventually propose **Arbitrage** strategies (cross-venue funding spreads, spot-vs-perp basis) once Kubera has multi-venue data wired. **Market Making** is out of scope for Kubera — it requires low-latency infrastructure Kubera doesn't have.

**Dama's signal categories:**
- **Market microstructure** — book pressure, trade impulse, related trade
- **Model-based** — Black-Scholes, triangular arbitrage, implied chains
- **Rule-based** — time windows, iceberg order avoidance, queue position thresholds

→ The research agenda should **expand beyond market-taking rule-based signals** (which is what all current submissions are). Microstructure signals are possible today via `HyperliquidOrderbookProvider`; research agenda area #4 explicitly opens this. Model-based signals are possible via Flint's Jupiter perps / cross-venue basis primitives.

## Where Kubera deviates from Dama — and why

### Deviation 1: Explicit QSD role

Dama's research team self-governs — researchers argue among themselves about which signals to productionize. At Kubera scale, that's under-specified. QSD is an explicit judgment gate because AI agents need an explicit contract for "how do I know my work is good enough?" A human research team has informal standards; a subagent team needs formal ones.

### Deviation 2: Firm-per-platform

Dama's org is single-firm. Kubera's holding-company shape (multiple platform firms under a shared governance layer) is bigger than what Dama describes. The reason: Dama's firms trade one asset class; Kubera intends to trade multiple. Each asset class is a firm. If Kubera only ever trades crypto perps, this is overkill and we should collapse.

### Deviation 3: No explicit "Trader" role

Dama's "Trader" is the human who intervenes on the day's decisions. Kubera is designed for zero-human intervention up to `live_pending_signoff`. The `ops_flint` agent does what a human trader would do — monitor, escalate, kill. The only human is the CIO at the live_real gate.

### Deviation 4: No Compliance role yet

Dama lists Legal/Compliance as a core auxiliary function. Kubera has none because the POC trades paper only. When the first firm goes live_real with real capital, Compliance becomes a human role (not an agent). See [07-governance.md](./07-governance.md).

### Deviation 5: No dedicated data-engineering role

Dama's "data capture and recording" lives in Core Dev. Kubera folds it into `infra_flint` because at Kubera's scale (three markets, two tables) it's not worth the split. When the firm grows to 10+ markets + orderbook capture + ML feature stores, split out `data_engineer_flint`.

## Stage gates (Dama calls these "optimization and validation phase")

Dama describes the flow from idea to deployment. Kubera's stage machine is a literal implementation:

| Dama phase | Kubera stage | Responsible agent | Gate to advance |
|---|---|---|---|
| "conceptualize signal" | N/A (pre-ledger) | researcher_flint_* | researcher decides idea is worth submitting |
| "model pricing or rule logic" | `submitted` | orchestrator validator | structural checks only |
| "establish parameters requiring optimization" | `under_review` | qsd_flint | hypothesis review |
| "optimization phase" (variants, weights, windows) | Researcher does this BEFORE submitting — pre-registered | researcher_flint_* | self-gated; accountable via prior_art_check.related_signals_tried |
| "validation phase" (backtest simulator, reconciliation) | `approved` → `backtested` | tech_flint | backtest passes basic sanity (trades count > 0, not NaN) |
| "deployment" | `backtested` → `paper_trading` | auto-promoter + risk_flint | oos_sharpe ≥ threshold, risk sign-off |
| "intraday monitoring" | `paper_trading` → `live_simulated` | ops_flint + auto-promoter | paper days + sharpe + risk sign-off |
| (extended live sim) | `live_simulated` → `live_pending_signoff` | auto-promoter | more days + more sharpe + more risk |
| (capital allocation) | `live_pending_signoff` → `live_real` | **CIO (human)** | human judgment |

Dama's framework ends at "deployment". Kubera extends with two additional paper-shaped stages (`live_simulated`, `live_pending_signoff`) to give the holding company more data before committing real capital. This is more conservative than Dama's description and on purpose — Dama's firms have human PMs gating capital decisions; Kubera replaces that with multiple mechanical stages.

## What Kubera should add per Dama that isn't built

These are explicit gaps between Dama's framework and Kubera's current implementation — they're targets for future phases, not blockers for the migration.

1. **Walk-forward optimization.** Dama: "backtesting different settings and picking the best." Kubera currently uses a `walk_forward_sharpe = oos_sharpe * 0.5` proxy. Wire the real Flint `run_walk_forward` into `tech_flint` when researchers expose `parameters()` on their Strategy classes.

2. **Drop copy / monitoring GUI.** Dama explicitly names "drop copy and monitoring GUI (Dev) verify positions." Kubera has a dashboard (`orchestrator.dashboard`) but it's read-only and not a drop-copy. Build when first strategy goes live_real.

3. **AB testing in production.** Dama: "Live tweaking or AB testing in production." Not in scope for Kubera — our stages (paper, live_simulated, live_real) are sequential, not parallel. Revisit if live strategies need online tuning.

4. **Production reconciliation.** Dama: "Production reconciliation verifies live behavior matches backtests." `reconciler_flint` is designed for this but isn't written yet — it's a planned role, not an existing agent.

5. **Startup scripts and system orchestration.** Dama lists these as Core Dev. Kubera has `scripts/phase3_watchdog.sh` and the scheduler loop. They work but aren't exhaustive — formal startup-sequence doc is missing. Revisit when firm count > 1.
