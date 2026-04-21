# 09 — Open Questions

Things deliberately unresolved. The migration can start without these, but each will eventually force a decision. Ordered by urgency.

## Urgent (need decision before Step 7)

### Q1. Should risk_flint be an agent or a synchronous function?

**Context:** Risk evaluation is largely deterministic — read policy YAML, compute metrics against current book, return approve/veto. A Claude subagent isn't needed for determinism. But the *reasoning* QSD-style (why was this vetoed?) is qualitative.

**Options:**
- (a) Pure Python function. Fast, cheap, auditable. But vetoes are terse.
- (b) Claude agent every time. Slow + expensive; reasoning is rich.
- (c) Hybrid: function decides approve/veto, agent writes a reasoning paragraph only when vetoing. Best of both.

**Recommendation:** (c) for phase 3. Revisit if risk gets complex enough that the agent's judgment actually matters.

### Q2. Single QSD per firm, or one per researcher?

**Context:** A single QSD reviewing all research has the benefit of consistency (same judgment standard). But bottlenecks: if researcher tick frequency > QSD tick frequency, queue backs up.

**Options:**
- (a) One QSD per firm. (current design)
- (b) QSD-per-researcher. More parallel, but inconsistent judgment.
- (c) One QSD per *theme* (e.g. `qsd_funding`, `qsd_microstructure`).

**Recommendation:** (a). Upgrade to (c) if the firm grows enough themes. (b) is almost never right because it creates the "everyone passes my friend's work" problem.

### Q3. When does `qt_flint` split off from `qsd_flint`?

**Context:** QSD does hypothesis review AND code review in the initial design. These are different skills.

**Options:**
- (a) Always merged (current phase 3 plan).
- (b) Split immediately — two roles, two prompts.
- (c) Split when qsd's code-review tokens > 30% of its total.

**Recommendation:** (c). Not premature, not too late.

## Important (need decision by Step 10)

### Q4. How do researchers discover new data sources?

**Context:** Researchers may want datasets that aren't in `data/flint.duckdb`. Currently the flow is: researcher flags in `data_requirements.sources`, operator manually pre-seeds. Doesn't scale.

**Options:**
- (a) Operator stays in the loop for every new dataset. Slow but gated.
- (b) `infra_flint` auto-downloads any provider named in `data_requirements.sources` if it's in the Flint-supported list. Faster but risks data sprawl.
- (c) Hybrid: auto-download if provider is pre-approved in a whitelist; ask operator for anything else.

**Recommendation:** (c). Start with the operator in the loop (phase 3); move to (c) when > 2 new data requests per week.

### Q5. What's the right granularity for `promotion_rules`?

**Context:** Currently one ruleset per platform (3 rules: bt_to_paper, paper_to_livesim, livesim_to_pending). All strategies in the platform use the same thresholds.

**Options:**
- (a) Per platform (current).
- (b) Per platform × strategy category (e.g. bar_thrust uses different thresholds than cross_sectional).
- (c) Per platform × researcher (track record weighted).
- (d) Adaptive (rules tune themselves based on historical success).

**Recommendation:** (a) forever, unless specific strategy category dictates different thresholds. (d) sounds good but is over-engineering for small N.

### Q6. How does Kubera handle multiple CIOs / multiple operators?

**Context:** Currently one operator. If Kubera becomes a tool others use, multi-operator access control matters.

**Options:**
- (a) Single operator, delegate via social means (multi-operator = git collaborators). Current.
- (b) User accounts in the dashboard with role-based access.
- (c) Separate Kubera instances per operator, sharing only market data.

**Recommendation:** (a) until there's actually a second operator asking.

## Architectural (revisit in 6 months)

### Q7. Should the scheduler be replaced with a proper workflow engine?

**Context:** The current scheduler is ~1000 LOC of Python `while True: tick(); sleep(interval)`. Functional but not production-grade. Real workflow engines (Temporal, Airflow, Dagster) have retry logic, DAG dependencies, observability, etc.

**Options:**
- (a) Keep Python scheduler. Rewrites needed as complexity grows.
- (b) Migrate to Temporal. Adds infra (Temporal server) but gives durability, retries, workflow versioning.
- (c) Dagster or Prefect.

**Recommendation:** (a) until the scheduler code > 3000 LOC. Then reconsider.

### Q8. Where does feature engineering live?

**Context:** Currently each researcher computes their own features (rolling z-scores, regime flags, etc.) inside their Strategy class's `on_candle`. Duplicated work.

**Options:**
- (a) Stay decentralized. Ok for small N researchers.
- (b) `feature_flint` role maintains a library in parquet under `firm/flint/features/`.
- (c) A feature store service (Feast, Tecton).

**Recommendation:** (a) until 2+ researchers duplicate the same feature. Then (b). (c) is enterprise-scale.

### Q9. What's the actual capital deployment schedule?

**Context:** The architecture supports live_real with real capital, but the operator hasn't committed to a timeline. Every piece of the live path (live_executor, real broker API, slippage monitoring) has nontrivial cost.

**Options:**
- (a) Never commit until Kubera has 3+ strategies with 60+ day live_simulated Sharpe > 1.0.
- (b) Commit to live_real date after phase 3 completes; build toward that.
- (c) Never go live — Kubera as research tool only.

**Recommendation:** (a). Building for live when we have no proven strategies is premature.

### Q10. Integration with an external data vendor vs. self-built providers?

**Context:** Kubera's Flint firm currently uses only free data (Pyth, Hyperliquid, etc.). Paid data (Kaiko, CryptoCompare, Tardis) is higher quality + more markets + richer granularity.

**Options:**
- (a) Stay free-data only.
- (b) Operator pays for Kaiko + integrates; Kubera adds a `KaikoProvider`.
- (c) Partner-model: data vendor gives API access in exchange for X.

**Recommendation:** (a) until we have evidence free data is the bottleneck. Measure reconciler drift; if data quality is the cause, upgrade.

## Parked (revisit if circumstances change)

### Q11. Alternatives to Flint as the crypto platform

If Flint becomes unmaintained or has an unresolvable limitation, alternatives:
- **Backtrader + CCXT** — less mature, less Crypto-native
- **VectorBT** — faster, but paper/live story weaker
- **Hummingbot** — market-maker-focused
- **Nautilus Trader** — promising, more C++

Revisit if Flint development stalls.

### Q12. Alternative to DuckDB as the data store

DuckDB is great for our scale but the lock-conflict with `flint serve` was a pain (RUNBOOK §9.11). Alternatives:
- **Postgres** — overkill for local-first, but works concurrent writers.
- **SQLite + extensions** — timeseries extensions are immature.
- **Parquet files + a query layer (Polars, DuckDB reading parquet)** — the direction Flint itself may go.

Revisit if we hit DuckDB's performance wall (probably around 100M+ candles per market).

## Questions the architecture deliberately does NOT ask

- **Which specific alpha strategies should Kubera trade?** — Research team's job, not architecture's.
- **What Sharpe is good enough?** — Depends on capacity, leverage, other factors. Phase 3 target is 1.0 OOS as a proof-of-concept, not a forever target.
- **Should Kubera use ML / neural nets / transformers for signal generation?** — Researcher's call. The Strategy class can import torch (well, not currently — add to allowed-imports if a researcher actually needs it).
- **Should Kubera trade its founder's personal account?** — Governance question for the operator.
