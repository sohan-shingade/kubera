# Kubera v2: Autonomous Quant Research Firm

## Design Philosophy

Kubera v2 is an autonomous quantitative research firm where LLM agents serve as **research automation** — they write code, generate hypotheses, engineer factors, and investigate anomalies. **All trading decisions are algorithmic.** No LLM in the execution path. Ever.

```
Renaissance model:  Humans write code that finds patterns → Code trades
Kubera v2 model:    LLM agents write code that finds patterns → Code trades
```

> LLM = researcher with a keyboard, not a portfolio manager with opinions

### Core Principles

1. **If it can be a number, it must be a number.** LLMs touch code and text, never trading decisions.
2. **Iterative, not linear.** Research is a feedback loop with memory, not an assembly line.
3. **Data as a service.** Researchers request data; a dedicated agent finds, cleans, and stores it.
4. **Risk is math.** CVaR, drawdown limits, position sizing — all deterministic. Zero LLM.
5. **Overfitting is the enemy.** Monte Carlo, walk-forward, cost sensitivity, signal sanity — the gauntlet is real.
6. **Memory compounds.** Experience store tracks what works, what fails, and why. 3x yield improvement (FactorMiner, arXiv 2602.14670).
7. **Simplicity over elegance.** Every component earns its complexity. Premature abstraction is a liability.

### Research Foundation

Informed by adversarially verified research across 27 sources and 6 major agentic quant systems:

| System                      | Venue            | Key Pattern Adopted                                |
| --------------------------- | ---------------- | -------------------------------------------------- |
| R&D-Agent-Quant (Microsoft) | NeurIPS 2025     | Hypothesis-implementation-validation-feedback loop |
| QuantEvolve (Qraft)         | arXiv 2510.18569 | Quality-diversity in strategy generation           |
| AlphaAgent                  | KDD 2025         | AST-based structural novelty enforcement           |
| FactorMiner (Tsinghua)      | arXiv 2602.14670 | Experience Memory (3x yield), forbidden directions |
| Alpha-GPT                   | EMNLP 2025       | Human-in-loop interaction model                    |
| QuantaAlpha                 | arXiv 2602.07085 | Complexity regularization, semantic consistency    |

Additional: Two Sigma (data-as-code), Man Group (ArcticDB), TradingAgents (arXiv 2412.20138), ATLAS (arXiv 2510.15949), TrustTrade (arXiv 2603.22567), FinMem (arXiv 2311.13743), FinCon (NeurIPS 2024), Agentic Trading Survey (arXiv 2605.19337), ExpeL (arXiv 2308.10144, AAAI 2024).

**Look-ahead bias research:** Profit Mirage (arXiv 2510.07920), All Leaks Count / Shapley-DCLR (arXiv 2602.17234), MemGuard-Alpha / CMMD (arXiv 2603.26797), Look-Ahead-Bench (arXiv 2601.13770).

> All citations verified 2026-06-06. Previously cited "+942% Sharpe" (TradingAgents) was fabricated — removed. Tool receipt "94.2% detection" was real but architecturally unnecessary — removed.

### Design Audit

This document reflects critical audits (2026-06-03, 2026-06-06) and an external design review (2026-06-06). Changes from reviews: fabricated citations removed, HMAC tool receipts removed (architecture eliminates threat model), LLM boundary reframed honestly, inverse-ramp formula/table contradiction fixed, idempotency key timestamp bug fixed, retry bounds added. Look-ahead bias and strategy monoculture sections added. Undesigned flows expanded from 10 to 21.

### Venue & Jurisdiction (GAP-0)

**Decision (2026-06-10): Hyperliquid, operated from a non-US jurisdiction.** Hyperliquid's Terms of Use §1.5 designate US persons as Restricted Persons; access is IP-geofenced and VPN circumvention is itself a ToS breach with assets behind the breach. The Phase-2 diversification candidates (Binance, OKX international) carry the same US restriction. **This design therefore requires the operator to be legally outside US restrictions.** This is a hard operating precondition, not a footnote.

Documented alternative if a US path is ever needed: CFTC-regulated US perps opened May–June 2026 — Coinbase Derivatives nano BTC/ETH perps (0% maker / 0.03% taker, ~10x max leverage, 1/100-BTC contract granularity → min viable ~$5-10k/strategy), Kraken/Bitnomial announced. Switching venue requires re-deriving every fee, funding, leverage, and capacity number in this document.

Venue parameters this design assumes (Hyperliquid, verified June 2026):

| Parameter                              | Value                                                                                           |
| -------------------------------------- | ----------------------------------------------------------------------------------------------- |
| Taker fee (base tier, <$5M 14d volume) | 0.045% of notional                                                                              |
| Maker fee (base tier)                  | 0.015% of notional                                                                              |
| Funding settlement                     | **Hourly** (1/8 of computed 8h rate), capped 4%/hr, on oracle-price notional                    |
| Min order value                        | $10 notional; per-asset `szDecimals` size steps                                                 |
| Margin modes                           | Cross (default) or isolated; maintenance = ½ initial at max leverage                            |
| Rate limits                            | Address-based: 1 request per 1 USDC cumulative volume, 10k initial buffer; IP: 1,200 weight/min |
| Native deadman                         | `scheduleCancel` action (exchange-side cancel-all at time T)                                    |
| Sub-accounts                           | Separate margin AND separate rate limits per sub-account                                        |

**2026-06-10 deep audit (five-agent: consistency, market landscape, perp-domain, overengineering, production ops — full report in `KUBERA_V2_AUDIT.md`):** venue/jurisdiction section added (GAP-0: Hyperliquid, non-US operations), full fee/funding cost model added (hourly funding, taker/maker fees, cost-drag accounting), Live Execution Layer designed (order state machine, position reconciliation, rate-limit budget, 3-leg deadman via `scheduleCancel`), strategy-code sandboxing and secrets design added, Deflated Sharpe added to gauntlet, capital ramp simplified to 2 stages (paper → live with human signoff at first real dollar), billing migrated to Claude Agent SDK and verified against the June 15, 2026 credit-pool regime, gauntlet pass criterion unified on tiered model, correlation gate unified at 0.4 hard reject. Scope decisions: **kept** Honker, Data Agent, LLM lesson extraction, trace/span hierarchy; **deferred with re-add triggers** (see Deferred Subsystems appendix): 3-layer sentiment pipeline, look-ahead detection layers 3-7, monoculture gates beyond correlation, drift-detector ensemble + Bayesian beliefs + health scores, sqlite-vec/embeddings, prompt canary infrastructure, CCXT multi-venue.

---

## Architecture Overview

```mermaid
graph TB
    subgraph Service Layer
        DATA[Data Team + Sentiment]
        RISK[Risk Engine]
        HONKER[Honker Queues + Streams]
    end

    subgraph Research Layer
        IDEATE[Ideate] --> BUILD[Build]
        BUILD --> TEST[Test]
        TEST --> LEARN[Learn]
        LEARN --> IDEATE
    end

    subgraph Deployment Layer
        GAUNTLET[Statistical Gauntlet] --> CODEREVIEW[Code Review]
        CODEREVIEW --> PAPER[Paper Trading - testnet API]
        PAPER -->|human signoff| LIVE[Live - inverse ramp]
    end

    subgraph Execution Layer
        EXEC[Live Executor]
        RECON[Position Reconciler]
    end

    DATA -.->|data + regime| IDEATE
    RISK -.->|constrain| TEST
    TEST -->|survivors| GAUNTLET
    RISK -.->|monitor| PAPER
    RISK -.->|monitor| LIVE
    LIVE --> EXEC
    EXEC -.->|fills + positions| RECON
    RECON -.->|truth| RISK
    LIVE -->|decay/retire| LEARN
    PAPER -->|fail| LEARN
```

### LLM Boundary (Honest Framing)

The LLM does not pull the trigger — but it **authors the strategy code that does.** The real chain is: LLM writes code → deterministic gauntlet validates → a second LLM (Code Reviewer) checks for bugs/leakage → human signs off for real capital. This is a defensible architecture, but it is "one step removed," not "completely removed."

**The human signoff gate is the actual safety control for real capital.** Everything before it — gauntlet, code review, paper trading — is defense-in-depth that reduces the burden on the human, not a replacement for human judgment on the final promotion.

```mermaid
graph LR
    subgraph LLM Agents
        R[Researcher]
        CR[Code Reviewer]
        DA[Data Agent]
        AN[Analyst]
    end

    subgraph Deterministic
        SG[Statistical Gauntlet]
        RE[Risk Engine]
        PC[Portfolio Constraints]
        RS[Regime Signals]
        DP[Deployment Pipeline]
        DQ[Data QA]
        EX[Live Executor]
        LM[Learn Module]
    end

    R -->|code| SG
    SG -->|survivors| CR
    DA -->|data| DQ
    RE -->|events| AN
    RS -->|regime + fear/greed| R
    LM -->|lessons| R
    LM -->|lessons| AN
```

> **Audit note (OE-5, OE-7):** Original design had 8 LLM roles. Merged Ideator/Mutator/Combiner → one Researcher (3 modes). Merged Risk Investigator + Post-Mortem Analyst → one Analyst (2 modes). Merged Data Scout + Data Engineer → one Data Agent. Cuts LLM surface area in half.

### Component Summary

| Component                 | Type                   | Role                                                              |
| ------------------------- | ---------------------- | ----------------------------------------------------------------- |
| **Honker**                | SQLite extension       | Queues, streams, notify, cron — coordination backbone             |
| **Research Scheduler**    | Deterministic          | Weighted allocation across research modes                         |
| **Researcher**            | LLM (1 agent, 3 modes) | Generates, varies, or combines strategies                         |
| **Code Reviewer**         | LLM                    | Checks for look-ahead bias, data snooping, temporal contamination |
| **Data Agent**            | LLM                    | Finds data sources AND writes ETL pipelines                       |
| **Data QA**               | Deterministic          | Validates data quality, gaps, PIT correctness                     |
| **Sentiment (minimal)**   | Deterministic          | Fear & Greed index only — full 3-layer pipeline deferred          |
| **Analyst**               | LLM (1 agent, 2 modes) | Investigates circuit breakers OR extracts lessons                 |
| **Statistical Gauntlet**  | Deterministic          | Tiered overfitting test battery (mandatory + quality + bonus)     |
| **Risk Engine**           | Deterministic          | CVaR, drawdown, position sizing, circuit breakers                 |
| **Live Executor**         | Deterministic          | Order state machine, idempotent order IDs, rate-limit budget      |
| **Position Reconciler**   | Deterministic          | Exchange-vs-ledger diff on startup + every 5 min                  |
| **Learn Module**          | Deterministic + LLM    | Extracts lessons from ALL outcomes (LLM contrastive extraction)   |
| **Portfolio Constraints** | Deterministic          | Correlation rejection (0.4 hard), exposure, netting               |
| **Regime Signals**        | Deterministic          | Continuous trend + volatility metrics + Fear & Greed              |
| **Capital Allocator**     | Deterministic          | Enforces Σ allocations ≤ 100% and margin utilization budget       |
| **Deployment Pipeline**   | Deterministic          | Paper (testnet) → live (human signoff), inverse ramp              |

**LLM agents: 4 roles** (researcher, code reviewer, data agent, analyst)
**Deterministic components: 12** (Honker, scheduler, data QA, gauntlet, risk, executor, reconciler, learn, portfolio, regime, allocator, deployment)

---

## 0. COORDINATION BACKBONE (Honker)

v1 uses polling (`SELECT ... WHERE status='pending'` every 60s). v2 replaces this with [Honker](https://github.com/russellromney/honker) — a SQLite extension providing Postgres-style NOTIFY/LISTEN with durable pub/sub, task queues, and event streams. Same SQLite file. No broker. No Redis. ~1-2ms wake latency.

> **Decision (2026-06-10, resolves flow #20):** Honker is kept despite being alpha software. Risk controls: (a) pin to a specific audited commit, build in CI, vendor the binary; (b) maintain the v1 polling scheduler as a tested fallback behind a config flag — if Honker misbehaves, flip to polling without code changes; (c) Honker tables live in the same ledger.db, so every backup/restore covers them.

### Why Honker

- **Transactional coupling** — jobs, events, and business writes commit or rollback together. No dual-write bugs.
- **~1ms dispatch** vs 60s polling. Research pipeline goes from minutes to milliseconds.
- **Durable streams** — Galea events never lost. Dashboard replays from offset. Consumer reconnects without gaps.
- **Dead letter queue** — failed agent sessions automatically tracked for post-mortem.
- **Built-in cron** — recurring tasks (data freshness, risk snapshots, regime updates) without manual tick logic.

### Three Primitives Mapped to Kubera

```mermaid
graph LR
    subgraph Queues
        RQ[research_queue]
        DQ[data_request_queue]
        BQ[backtest_queue]
        CRQ[code_review_queue]
    end

    subgraph Streams
        ES[events_stream]
    end

    subgraph Notify
        RA[risk_alerts]
        CB[circuit_breakers]
    end

    RQ -->|claim| RESEARCHER[Researcher]
    DQ -->|claim| DATAAGENT[Data Agent]
    BQ -->|claim| FLINT[Flint Bridge]
    CRQ -->|claim| CODEREV[Code Reviewer]
    ES -->|subscribe| GALEA[Galea]
    ES -->|subscribe| DASH[Dashboard]
    CB -->|listen| RISKENG[Risk Engine]
```

| Kubera Need          | Honker Primitive             | Replaces                            |
| -------------------- | ---------------------------- | ----------------------------------- |
| Research dispatch    | `Queue("research")`          | Polling signals table               |
| Data requests        | `Queue("data_requests")`     | Polling data_requests table         |
| Backtest dispatch    | `Queue("backtest")`          | Polling approved signals            |
| Code review dispatch | `Queue("code_review")`       | Polling gauntlet survivors          |
| Galea events         | `Stream("events")`           | HTTP POST (soft-fail)               |
| Dashboard updates    | `Stream("events").subscribe` | In-memory queue.Queue SSE           |
| Risk alerts          | `Notify("risk_alerts")`      | Nothing (gap)                       |
| Circuit breaker fire | `Notify("circuit_breakers")` | Write to ledger, hope someone reads |
| Recurring tasks      | Honker cron scheduler        | Manual scheduler tick logic         |

### Transactional Coupling Pattern

```python
with db.transaction() as tx:
    tx.execute("UPDATE signals SET status='approved' WHERE id=?", [sig_id])
    backtest_queue.enqueue({"signal_id": sig_id}, tx=tx)
    events_stream.publish({"type": "signal_approved", "id": sig_id}, tx=tx)
    # ALL commit together or NONE do
```

### Queue Workers

Each agent type runs as a queue worker claiming jobs:

```python
async for job in research_queue.claim("researcher-1"):
    result = run_researcher(job.payload)  # Claude Agent SDK call (subscription billing — see §0b)
    if result.success:
        with db.transaction() as tx:
            # Idempotency check: skip if this job already produced output
            existing = tx.execute(
                "SELECT 1 FROM signals WHERE idempotency_key = ?",
                [job.payload["idempotency_key"]]
            ).fetchone()
            if existing:
                job.ack()
                continue

            # All BUSINESS writes atomic: signal + downstream queue + event
            tx.execute("INSERT INTO signals (...) VALUES (...)", result.artifacts)
            backtest_queue.enqueue(result.artifacts, tx=tx)
            events_stream.publish({"type": "research_complete", ...}, tx=tx)
        job.ack()  # AFTER the transaction commits — Honker's ack does not take tx=
                   # (verified against source 2026-06-11). Crash in the gap between
                   # commit and ack = redelivery; the idempotency check above absorbs it.
    else:
        # Failure path (corrected 2026-06-11 vs honker 0.2.6 source): bare no-ack only
        # redelivers after visibility timeout — it never dead-letters, even past
        # max_attempts. Explicit job.retry() is required; once attempts are exhausted
        # it moves the job to _honker_dead. coordination.process_job encodes this.
        job.retry(job.id, worker_id, delay_s=0, error=result.error)
        events_stream.publish({"type": "research_failed", "error": result.error})
```

### Failure Modes and Handling

| Failure                                    | What Happens                                                                                                                                                                                                   | Resolution                                                                                                                 |
| ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| Crash during transaction                   | SQLite rolls back. Clean state.                                                                                                                                                                                | Automatic — ACID.                                                                                                          |
| Crash after commit, before next claim      | Job acked, writes committed.                                                                                                                                                                                   | No issue — work is done.                                                                                                   |
| Worker crashes mid-processing (before ack) | Visibility timeout expires (**45 min** — must exceed max agent session length, v1 caps sessions at 30 min; 300s would re-dispatch healthy long sessions and duplicate LLM spend). Job becomes claimable again. | Another worker retries. Idempotency key prevents duplicate writes.                                                         |
| Worker succeeds but crashes before ack     | Same as above — reprocessed.                                                                                                                                                                                   | Idempotency check skips duplicate.                                                                                         |
| Downstream service down (Flint offline)    | Backtest job sits in queue.                                                                                                                                                                                    | Worker retries on next claim. After `max_attempts = 3`, dead-lettered.                                                     |
| Galea/dashboard subscriber offline         | Stream events persist.                                                                                                                                                                                         | Subscriber replays from last committed offset on reconnect.                                                                |
| API error (Claude returns 500)             | Agent session fails. Job not acked.                                                                                                                                                                            | Honker retries with exponential backoff. Agent system circuit breaker pauses all dispatch if success rate drops below 50%. |

**Key principle (corrected 2026-06-11 after source audit):** business writes + downstream `enqueue(tx=)` + `publish(tx=)` are atomic in ONE transaction — that kills the dual-write bug class, and it's verified against Honker source. `job.ack()` however does NOT take a `tx=` parameter (architectural, not an omission) — ack always auto-commits separately, AFTER the business transaction. So "wrote but didn't ack" remains possible and is handled by design: at-least-once delivery + the idempotency check at the top of the worker loop. "Acked but didn't write" is impossible (ack only ever follows a committed transaction).

**Idempotency keys** are therefore load-bearing, not belt-and-suspenders: every worker output table carries an `idempotency_key` derived from the job, checked before writing. Crash after commit but before ack → redelivery → idempotency check skips → ack.

**Dead letter investigation:** Jobs in `_honker_dead` are consumed by the Analyst agent (investigation mode, via its `read_dead_letters` tool) which extracts lessons about why the failure happened. This feeds back into the Learn module.

**Notify durability for breakers:** Honker Notify is fire-and-forget — if the breaker listener is down when a breaker fires, the notification is lost. For circuit breakers (the most safety-critical signal), the durable path is canonical: breaker events are **written to `circuit_breaker_log` and published to the durable `events_stream` inside the firing transaction**; the Notify channel is a low-latency wake-up only. The alert subscriber replays the stream from its last committed offset on restart, so no breaker event is ever silently dropped.

### Honker Cron for Recurring Tasks

```python
# API verified against honker 0.2.6 source 2026-06-11 (pin: honker==0.2.6)
from honker import Scheduler, crontab

sched = Scheduler(db)  # db.scheduler() does not exist in 0.2.6
sched.add(name="risk_snapshot",  queue="risk_snapshots", schedule=crontab("*/5 * * * *"))
sched.add(name="data_freshness", queue="data_checks",    schedule=crontab("*/15 * * * *"))
sched.add(name="regime_update",  queue="regime",         schedule=crontab("0 * * * *"))
# Leader election via _honker_locks — only one scheduler process fires per cluster.
```

---

## 0b. CONTEXT MANAGEMENT AND RAG

Each agent is a one-shot Anthropic SDK call — no conversation continuity, no persistent state between sessions. Every call gets a **constructed system prompt + user message + typed tools**. Context management = how we assemble that call efficiently as the knowledge base grows.

### The Problem

These grow unbounded:

- Lessons — 50 at bootstrap → thousands over months
- Factor registry — 0 → hundreds
- Forbidden directions — 5 seed → hundreds

Without retrieval, dumping everything into the prompt = 100K+ tokens of noise. FinMem found K=5 optimal for risk-adjusted stability (lowest drawdown), with diminishing/degrading returns beyond that for stability-oriented retrieval.

### SDK Call Structure

> **Billing-critical (2026-06-10 audit):** Programmatic agent calls MUST go through the **Claude Agent SDK** (`claude-agent-sdk`, subscription auth) — NOT the raw `anthropic` Python SDK. Raw `anthropic.Anthropic()` Messages API calls bill to a pay-as-you-go API key, not the Max plan's Agent SDK credit pool. The June 15, 2026 billing regime (confirmed): Max 20x includes a **$200/month Agent SDK credit**, burned at standard API token rates, no rollover, hard-stops when exhausted. The entire cost model in Section 7 depends on calls taking the Agent SDK path. **Phase 0 includes an empirical billing verification: one metered test call, confirm it draws from the credit pool, before any throughput is enabled.**

Each agent call is one Agent SDK session with a constructed system prompt, user message, and typed tools:

```python
from claude_agent_sdk import query, ClaudeAgentOptions

async def run_agent(agent_role, assembled_context):
    options = ClaudeAgentOptions(
        model=select_model(agent_role),       # Opus/Sonnet/Haiku per role (current aliases, see §10)
        system_prompt=load_system_prompt(agent_role),  # STATIC: cached across calls
        allowed_tools=load_tools(agent_role), # typed tools per role
        max_turns=MAX_TURNS[agent_role],      # hard bound on tool-use loop
    )
    async for message in query(prompt=assembled_context, options=options):
        ...  # collect tool_use results; final structured output via submit tool
```

| Channel       | What goes in                               | Cached?                                  |
| ------------- | ------------------------------------------ | ---------------------------------------- |
| system prompt | Agent role, rules, behavioral instructions | Yes (5-min TTL prompt cache)             |
| tools         | Typed tool definitions per agent role      | Yes (requires explicit cache breakpoint) |
| user message  | Retrieved context + task-specific content  | No (unique per session)                  |

### Tiered Context Assembly

```mermaid
graph TB
    subgraph Cached - system + tools
        SYS[System prompt]
        TOOLS[Typed tool schemas]
    end

    subgraph Dynamic - user message
        AGENDA[Research agenda]
        REGIME[Regime snapshot]
        TASK[Task context]
        LESSONS[Retrieved lessons K=5x3]
        FORBIDDEN[Forbidden dirs top 10]
        FACTORS[Factor summary top 10]
        SENTIMENT[Fear and Greed snapshot]
    end

    subgraph Available via tool calls
        CATALOG[Data catalog]
        OUTCOMES[Past outcomes]
        HEALTH[Strategy health]
    end

    SYS --> CALL[Agent SDK call]
    TOOLS --> CALL
    AGENDA --> CALL
    REGIME --> CALL
    TASK --> CALL
    LESSONS --> CALL
    FORBIDDEN --> CALL
    FACTORS --> CALL
    SENTIMENT --> CALL
```

### Token Budget

| Part               | Source                         | Tokens     | Cached?    |
| ------------------ | ------------------------------ | ---------- | ---------- |
| `system`           | Agent role + rules             | ~2,000     | Yes        |
| `tools`            | Typed tool definitions         | ~1,000     | Yes        |
| `user` — always    | Task context + regime + agenda | ~1,700     | No         |
| `user` — retrieved | Lessons K=5x3 layers           | ~2,000     | No         |
| `user` — retrieved | Forbidden directions top 10    | ~1,000     | No         |
| `user` — retrieved | Factor registry top 10         | ~1,000     | No         |
| `user` — retrieved | Fear & Greed snapshot          | ~100       | No         |
| **Total**          |                                | **~9,200** | ~3K cached |

At ~9K tokens out of 200K context, agent has ~190K for reasoning, tool calls, and code generation.

**On-demand via tools:** Data catalog, past outcomes, strategy health — agent calls typed tools (`read_catalog`, `read_outcomes`) only when needed. Not injected upfront.

### Retrieval Pipeline

> **Decision (2026-06-10, resolves flow #21):** sqlite-vec and embeddings are **dropped from v2.0**. The corpus is 50 lessons at bootstrap, ~1000 after a year. At < a few hundred rows, plain SQL retrieval by type/family/importance/recency does the job — no embedding provider (which would have been an unbudgeted second vendor: 1536 dims implied OpenAI), no alpha-quality extension in the ledger. **Re-add trigger:** lesson citation rate (tracked metric) flat or falling while corpus exceeds ~300 — then start with brute-force NumPy cosine over an `embedding BLOB` column (<10ms at this scale) before considering sqlite-vec.

```python
def build_agent_context(agent_role, task_context, regime):
    """Assemble the user message for an agent session."""

    lessons = retrieve_lessons(          # plain SQL, no embeddings
        family=task_context.strategy_family,
        regime=regime, k_per_layer=5,
        # per layer: WHERE lesson_type IN (...) AND (conditions match regime/family OR conditions IS NULL)
        # ORDER BY importance DESC, temporal_score DESC LIMIT 5
        # temporal_score = exp(-ln(2) * days_since(last_validated) / half_life_days)
    )
    forbidden = retrieve_forbidden(      # plain SQL
        family=task_context.strategy_family, k=10,
        # WHERE status='forbidden' ORDER BY failure_count DESC, last_attempt DESC LIMIT 10
    )
    factors = retrieve_relevant_factors(family=task_context.strategy_family, k=10)
    fear_greed = get_fear_greed_snapshot()

    return "\n\n".join([
        format_task(task_context),
        format_regime(regime),
        load_research_agenda(),
        format_lessons(lessons),        # wrapped in <lessons> XML tags
        format_forbidden(forbidden),    # wrapped in <forbidden> tags
        format_factors(factors),
        format_fear_greed(fear_greed),
    ])
```

Pre-flight forbidden-direction matching (the 0.85-embedding-similarity check) is replaced at v2.0 by: exact theme/market match + keyword overlap against `forbidden_directions.description`. Cruder, but the forbidden list is < 100 entries and human-readable; the researcher also sees the top-10 list in its prompt.

### Prompt Caching

5-minute TTL server-side caching on the static system prompt + tool schemas (~3K tokens).

- **Cache write:** 25% surcharge on first call; **cache hit:** 90% discount within 5 min
- Caveat: hits require same-prefix calls within the TTL — at ~5 sessions/day spread across cron dispatches, hits are rare. Savings ≈ $1/month at bootstrap throughput; treat as free but immaterial. Note: Haiku's minimum cacheable prefix is 4096 tokens — a ~3K prefix won't cache on Haiku at all.

### Context Rot Prevention

| Problem                         | Mechanism                                                       |
| ------------------------------- | --------------------------------------------------------------- |
| Lessons go stale                | Half-life decay (30d-365d). Temporal score drops exponentially. |
| Forbidden directions irrelevant | `retry_after_regime_change` status. Periodic re-evaluation.     |
| Factor registry bloat           | Only active/decaying factors in retrieval. Retired excluded.    |
| Regime outdated                 | Recomputed fresh per call. Never cached.                        |
| Research agenda drift           | Operator reviews monthly. Yield-based updates.                  |
| Fear & Greed stale              | Freshness check at dispatch. Stale = excluded.                  |

### Why Not a Full RAG Stack?

Kubera runs on one machine with one SQLite file. Separate vector DB adds coordination, infrastructure, latency, and failure modes. At v2.0 corpus sizes, plain SQL retrieval in the same ACID transaction beats any vector stack on simplicity. Same file. Same backup. Embeddings come back (brute-force first) only when retrieval quality is measurably the bottleneck.

---

## 0c. AGENT COMMUNICATION AND INTEGRITY

Agents don't talk to each other. They read/write a shared SQLite blackboard (validated by LbMAS, arXiv 2507.01701: blackboard outperforms baselines by 13-57%). Honker notifies when state changes. This avoids the "telephone effect" (arXiv 2502.20258: chains degrade information regardless of length).

The risk: agents hallucinate, write garbage to the blackboard, and downstream agents treat it as fact. 41.77% of multi-agent failures come from specification problems (MAST taxonomy). Solution: an integrity layer.

### Principle: LLMs Propose, Tools Compute

Agents **never** compute numerical results. Sharpe ratios, IC values, drawdowns, correlations — all computed by deterministic Python functions reading from SQLite. Agents reason about results. This is the single most important architectural decision (arXiv 2512.02227).

```mermaid
graph LR
    AGENT[LLM Agent] -->|request| TOOL[Deterministic Tool]
    TOOL -->|read| DB[SQLite DB]
    DB -->|verified result| TOOL
    TOOL -->|typed result| AGENT
    AGENT -->|structured output| VALIDATE[Schema Validator]
    VALIDATE -->|pass| WRITE[Write to Blackboard]
    VALIDATE -->|fail, max 2 retries| RETRY[Reject + Retry]
```

### Schema-Enforced Writes

Every agent output validated against a strict JSON schema before writing to the blackboard. Prevents the largest failure category.

```python
# Researcher output schema — submitted via tool_use
RESEARCHER_OUTPUT_SCHEMA = {
    "type": "object",
    "required": ["signal_id", "hypothesis", "direction", "confidence",
                 "evidence", "strategy_code", "prelim_backtest",
                 "min_capital_usd", "execution_style"],  # capacity deferral + cost model both key on these
    "properties": {
        "signal_id": {"type": "string"},
        "hypothesis": {"type": "string", "minLength": 50},
        "direction": {"enum": ["LONG", "SHORT", "NEUTRAL"]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "min_capital_usd": {"type": "number"},  # minimum capital for viability (REQUIRED)
        "execution_style": {"enum": ["maker", "taker", "mixed"]},  # declares fee model for backtest (REQUIRED)
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["source_table", "column", "value", "interpretation"],
            },
            "minItems": 1
        },
        "strategy_code": {"type": "string"},     # Flint Strategy class
        "prelim_backtest": {"type": "object"},    # bridge backtest results
        "lessons_applied": {                       # which lessons informed this
            "type": "array",
            "items": {"type": "string"},           # lesson_ids
        },
        "data_requests": {                         # missing data flagged
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "dataset_name": {"type": "string"},
                    "required_columns": {"type": "array"},
                    "frequency": {"type": "string"},
                    "market": {"type": "string"},
                    "min_start_date": {"type": "string"},
                    "source_hint": {"type": "string"},
                    "priority": {"type": "integer"},
                }
            }
        },
    }
}
```

Key additions to v1 schema:

- `data_requests` — researcher flags missing data inline. Auto-enqueued to data_request_queue on submit.
- `lessons_applied` — which lesson_ids the researcher cited. Tracks lesson citation rate (system metric).
- `min_capital_usd` — researcher estimates minimum capital for viability (REQUIRED — capacity deferral keys on it).
- `execution_style` — maker/taker/mixed declaration (REQUIRED — the backtest cost model simulates the declared style).
- **Regime at submission is server-stamped**, not agent-supplied: the `submit_strategy` tool records the current `regime_snapshots` row at write time. The LLM cannot falsify market context.

Every agent role has a defined schema. No free-text summaries in coordination tables.

### Why Tool Receipts Are Unnecessary Here

The Basu paper (arXiv 2603.10060) defends against agents self-reporting tool execution they didn't perform. But our "LLMs propose, tools compute" architecture already eliminates this threat: deterministic Python calls the tool, feeds structured data to the agent. The agent never self-reports tool execution, so it has no opportunity to fabricate one. Schema-enforced writes on the output side catch the remaining integrity risks without HMAC overhead.

### Deterministic Checkpoint Gates

Validation between every pipeline stage. Nothing propagates unverified.

```mermaid
graph TB
    R[Researcher Output] --> G1{Gate 1}
    G1 -->|schema valid + data exists| GAUNTLET[Statistical Gauntlet]
    G1 -->|fail| REJECT1[Reject + Log]

    GAUNTLET --> G2{Gate 2}
    G2 -->|tiered pass: 5 mandatory + 2 of 3 quality| CODEREVIEW[Code Reviewer]
    G2 -->|fail| REJECT2[Reject + Learn]

    CODEREVIEW --> G3{Gate 3}
    G3 -->|no look-ahead bias + claims verified| DEPLOY[Deployment]
    G3 -->|fail| REJECT3[Reject + Learn]

    style G1 fill:#fdcb6e,color:#000
    style G2 fill:#fdcb6e,color:#000
    style G3 fill:#fdcb6e,color:#000
```

| Gate   | After            | Checks                                                                                     |
| ------ | ---------------- | ------------------------------------------------------------------------------------------ |
| Gate 1 | Researcher       | Output schema valid, all cited data points exist in DB (max 2 retries → dead-letter)       |
| Gate 2 | Gauntlet         | Tiered pass: all 5 mandatory + ≥2/3 quality tests (deterministic, no LLM)                  |
| Gate 3 | Code Reviewer    | Claims verified against DB, no contradictions with existing assessments                    |
| Gate 4 | Paper period     | Live-paper consistency check (slippage, fill rate, funding)                                |
| Gate 5 | Before execution | All preceding gates pass, risk limits satisfied, **human signoff before ANY real capital** |

### Provenance on Every Write

Every agent write includes audit fields. Full traceability. Rather than repeating these six columns in every CREATE TABLE, **every agent-writable table carries them via a shared migration step** (the migration runner appends them to: signals, lessons, experience_store, forbidden_directions, gauntlet_results, strategy_outcomes, factor_registry, data_requests, data_catalog) — and the typed-tool write layer populates them on every INSERT. A table missing these columns fails the startup schema assertion.

```sql
-- Appended to all agent-writable tables by migration 0002_provenance
agent_id        TEXT,    -- which agent produced this
run_id          TEXT,    -- deterministic: SHA256(agent_role || task_params || data_snapshot_hash)
                         -- run_id IS the idempotency key — one identifier, one definition
prompt_hash     TEXT,    -- hash of the prompt used
model_version   TEXT,    -- e.g. claude-sonnet-4-6 (current alias, recorded per call)
schema_version  TEXT,    -- output schema version
created_at      TEXT
```

### Conflict Detection

When an agent writes an assessment contradicting an existing entry, flag it — don't silently override.

```sql
CREATE TABLE conflicts (
    conflict_id   TEXT PRIMARY KEY,
    table_name    TEXT NOT NULL,
    strategy_id   TEXT,
    field         TEXT NOT NULL,
    old_value     TEXT,
    new_value     TEXT,
    agent_id      TEXT,
    run_id        TEXT,
    created_at    TEXT NOT NULL,
    resolved      BOOLEAN DEFAULT 0
);
```

```python
def write_with_conflict_check(db, table, new_entry, conflict_fields):
    existing = db.execute(
        f"SELECT * FROM {table} WHERE strategy_id = ?",
        [new_entry["strategy_id"]]
    ).fetchone()

    if existing:
        for field in conflict_fields:
            if existing[field] != new_entry[field]:
                # Log conflict, keep both, alert operator
                db.execute(
                    "INSERT INTO conflicts (conflict_id, table_name, strategy_id, field, old_value, new_value, agent_id, run_id, created_at) VALUES (?,?,?,?,?,?,?,?,datetime('now'))",
                    [uuid4(), table, new_entry["strategy_id"], field, existing[field], new_entry[field], new_entry["agent_id"], new_entry["run_id"]]
                )
    # Write regardless, but conflict is logged and visible
```

### Idempotency Keys

Each agent run has a deterministic ID: `run_id = SHA256(agent_role || task_params || data_snapshot_hash)`. **run_id and the idempotency key are the same value** — one identifier, stamped into the queue payload by the enqueuer (dispatch cron), checked by the worker before writing. Migration `0003_idempotency` adds `idempotency_key TEXT` (indexed) to v1's `signals` table. Before writing results, check if a valid result for this ID exists. If so, skip. Prevents duplicate writes from crashed-and-retried agents.

> **Bug fix (2026-06-06):** Removed `timestamp_bucket` from the key. Two retries straddling a bucket boundary would get different keys, creating the exact duplicate the key exists to prevent. The key must be time-invariant — only the task identity matters.

### Preventing Repeated Work

| Problem                                            | Solution                                                              |
| -------------------------------------------------- | --------------------------------------------------------------------- |
| Two researchers independently discover same factor | Correlation check on factor registry before acceptance (existing)     |
| Data Agent fetches same dataset twice              | Cache key: `(source, symbol, date_range)`. Skip if exists in catalog. |
| Analyst re-investigates same circuit breaker event | Idempotency key on `circuit_breaker_log.event_id`                     |
| Researcher re-attempts a forbidden direction       | Forbidden directions check in prompt context (existing)               |
| Code Reviewer re-reviews unchanged code            | Hash strategy code. Skip if `code_hash` already reviewed.             |

### Summary: What This Prevents

| Failure Mode              | Prevention Mechanism                         | Research Source                           |
| ------------------------- | -------------------------------------------- | ----------------------------------------- |
| Hallucination propagation | Schema-enforced writes + DB existence checks | Architecture: LLMs propose, tools compute |
| Specification ambiguity   | Schema-enforced writes                       | MAST taxonomy (41.77% of failures)        |
| Telephone effect          | Blackboard pattern (no chains)               | arXiv 2502.20258                          |
| Numerical errors by LLM   | "LLMs propose, tools compute"                | arXiv 2512.02227                          |
| Agent drift               | One-shot sessions + pinned prompts           | arXiv 2601.04170                          |
| Duplicate work            | Idempotency keys + cache checks              | Standard                                  |
| Silent contradiction      | Conflict detection + logging                 | LbMAS (arXiv 2507.01701)                  |

---

## 1. DATA TEAM

Researchers shouldn't wrangle data. Data Team = internal service that finds, cleans, stores data on request.

### Data Request Flow

**The researcher does NOT wait for data.** Data acquisition can take 30+ minutes (find API, write ETL, download, QA). Blocking the researcher session wastes an expensive LLM call.

Instead: the researcher works with what exists and flags what's missing. The missing data is fulfilled asynchronously and available on the NEXT research cycle.

```mermaid
graph TB
    subgraph Researcher Session
        CHECK[Check data catalog] --> EXISTS{Data exists?}
        EXISTS -->|yes| USE[Use existing data]
        EXISTS -->|no| PIVOT{Can pivot hypothesis?}
        PIVOT -->|yes| ALT[Use alternative data + submit strategy]
        PIVOT -->|no| REQUEST[Submit data_request + skip this hypothesis]
        ALT --> SUBMIT[Submit strategy]
        USE --> SUBMIT
    end

    REQUEST --> QUEUE[data_request_queue]
    QUEUE --> AGENT[Data Agent fulfills async]
    AGENT --> QA[Data QA validates]
    QA --> CATALOG[Data catalog updated]
    CATALOG -.->|next cycle| CHECK
```

**Three outcomes per researcher session:**

1. **Data exists → use it.** Best case. Most common as catalog grows.
2. **Data missing but can pivot → submit strategy with available data + flag the gap.** Strategy still enters gauntlet. Data request queued for future.
3. **Data missing and can't pivot → submit data request only.** No strategy this session. Data Agent picks it up. Next research cycle can use it.

The v1 prompt already handles this: "If your hypothesis NEEDS data we don't have, flag the gap in `data_requirements.sources` and pick a different research direction for THIS submission."

### Standardized Data Requirements Schema

Data requests must be specific enough for the Data Agent to build the right thing without guessing. Vague requests ("I need liquidation data") produce wrong datasets.

```sql
CREATE TABLE data_requests (
    request_id      TEXT PRIMARY KEY,
    requested_by    TEXT,
    status          TEXT,    -- pending | building | qa | available | failed

    -- WHAT: exact specification
    dataset_name    TEXT NOT NULL,  -- e.g. "hyperliquid_sol_liquidations_hourly"
    description     TEXT NOT NULL,  -- human-readable purpose

    -- SCHEMA: what columns, what types
    required_columns TEXT NOT NULL, -- JSON array of column specs
    -- Example: [
    --   {"name": "timestamp", "type": "datetime", "description": "UTC hourly bucket"},
    --   {"name": "market", "type": "string", "description": "e.g. SOL-PERP"},
    --   {"name": "long_liquidation_usd", "type": "float", "description": "total long liquidations in USD"},
    --   {"name": "short_liquidation_usd", "type": "float", "description": "total short liquidations in USD"},
    --   {"name": "liquidation_count", "type": "integer", "description": "number of liquidation events"}
    -- ]

    -- COVERAGE: what date range, what frequency
    frequency       TEXT NOT NULL,  -- "1h" | "1d" | "8h" | "tick"
    market          TEXT NOT NULL,  -- "SOL-PERP" | "BTC-PERP" | "ALL"
    min_start_date  TEXT NOT NULL,  -- earliest date needed
    ideal_start_date TEXT,          -- preferred start (longer = better)

    -- SOURCE: where to get it
    source_hint     TEXT,           -- "try Hyperliquid API /info endpoint"
    source_docs_url TEXT,           -- link to API docs if known
    alternative_sources TEXT,       -- JSON array of fallback sources

    -- PRIORITY
    priority        INTEGER DEFAULT 1, -- 1=nice-to-have, 5=blocks multiple strategies
    blocked_strategies TEXT,        -- JSON array of strategy IDs waiting on this

    -- FULFILLMENT
    script_path     TEXT,           -- path to ETL script when built
    duckdb_table    TEXT,           -- table name when loaded
    quality_score   REAL,
    created_at      TEXT,
    fulfilled_at    TEXT,
    failure_reason  TEXT
);
```

### How the Researcher Submits a Data Request

The researcher uses a typed tool (not raw SQL):

```python
# Researcher tool definition
def request_data(
    dataset_name: str,
    description: str,
    required_columns: list[dict],  # [{"name": "...", "type": "...", "description": "..."}]
    frequency: str,                # "1h" | "1d" | "8h"
    market: str,                   # "SOL-PERP" | "BTC-PERP" | "ALL"
    min_start_date: str,           # "2024-01-01"
    source_hint: str = None,
    priority: int = 1,
) -> dict:
    """Request a new dataset from the Data Team. Fulfilled asynchronously."""
    # Validates schema, inserts into data_requests, enqueues to Honker
    # Returns: {"request_id": "...", "status": "pending", "queue_position": N}
    # (no fabricated time estimates — queue position is computable, ETA is not)
```

### What the Data Agent Receives

The Data Agent gets the structured request and knows EXACTLY what to build:

```
TASK: Fulfill data request req_abc123

Dataset: hyperliquid_sol_liquidations_hourly
Purpose: Researcher needs hourly liquidation volumes to test liquidation cascade momentum strategy

Required columns:
- timestamp (datetime): UTC hourly bucket
- market (string): e.g. SOL-PERP
- long_liquidation_usd (float): total long liquidations in USD
- short_liquidation_usd (float): total short liquidations in USD
- liquidation_count (integer): number of liquidation events

Frequency: 1h
Market: SOL-PERP
Minimum start date: 2024-01-01
Source hint: try Hyperliquid API /info endpoint
Priority: 3 (blocks 2 strategies)

Your output:
1. Write a Python ETL script to scripts/download_hyperliquid_liquidations.py
2. The script must produce a DuckDB table with EXACTLY the columns above
3. Submit via register_dataset — the DETERMINISTIC script runner executes it
   (sandboxed: no secrets in env, egress limited to whitelisted data hosts),
   loads data/flint.duckdb, then Data QA validates before catalog entry
4. Table name: hyperliquid_sol_liquidations_hourly

NOTE ON THIS EXAMPLE: Hyperliquid's /info endpoint has NO historical
liquidations endpoint. Liquidations are forward-collected from the WS trade
feed (liquidation-flagged fills) from collection start, or licensed from
Coinglass. Historical backfill before collection start is UNAVAILABLE — the
correct fulfillment is to register a forward-collection cron and mark the
dataset's start_date honestly. NEVER fabricate a proxy.
```

> The Data Agent **writes** scripts; it never executes them. A deterministic runner component executes registered scripts (also on their update schedule), in a sandbox with no secret access. This closes the gap where an LLM under instruction pressure fabricates data to satisfy a request.

### Data Catalog Schema Standardization

Every dataset in the catalog follows a consistent pattern. The `required_columns` from the request becomes the `schema` column of the catalog entry (included directly in the `data_catalog` CREATE TABLE below — `data_catalog` is a new v2 table, there is nothing to ALTER).

This means:

- Researcher can query catalog and know exactly what columns each dataset has
- Data QA validates actual data against declared schema
- New requests reference existing schemas: "I need something like pyth_sol_hourly but for DOGE-PERP"

### Priority and Deduplication

Multiple researchers might request the same data. The system handles this:

```python
def submit_data_request(request):
    # Check if equivalent request already exists
    existing = db.execute("""
        SELECT * FROM data_requests
        WHERE dataset_name = ? AND market = ? AND frequency = ?
        AND status IN ('pending', 'building', 'available')
    """, [request.dataset_name, request.market, request.frequency]).fetchone()

    if existing:
        if existing.status == 'available':
            return {"status": "already_available", "dataset": existing}
        else:
            # Bump priority if multiple strategies need it
            db.execute("""
                UPDATE data_requests
                SET priority = MAX(priority, ?),
                    blocked_strategies = json_insert(blocked_strategies, '$[#]', ?)
                WHERE request_id = ?
            """, [request.priority, request.strategy_id, existing.request_id])
            return {"status": "already_in_progress", "request_id": existing.request_id}

    # New request
    # ... insert and enqueue
```

### Data Agent

One LLM agent per request. Receives the structured `data_request` with exact column schema. Outputs a **committed script** (not ephemeral code) matching the existing pattern (`download_sol_perp_pyth.py`, `download_funding_hyperliquid.py`).

> **Audit note (OE-1):** Original had 3 LLM roles (Scout, Engineer, QA). Merged Scout + Engineer into one Data Agent — finding APIs and writing ETL is one continuous task. Data QA stays deterministic.

### Data QA (Deterministic)

```mermaid
graph LR
    D[Raw Dataset] --> S[Schema Check]
    S --> G[Gap Detection]
    G --> O[Outlier Detection]
    O --> ST[Staleness Check]
    ST --> P[PIT Verification]
    P --> I[Integrity Check]
    I -->|All pass| CAT[PASS - Enter Catalog]
    I -->|Any fail| FAIL[FAIL - Flag + Alert]

    style CAT fill:#00b894,stroke:#00b894,color:#fff
    style FAIL fill:#e17055,stroke:#e17055,color:#fff
```

| Check                      | What it catches                                                                                                                                                                                     |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Schema conformance         | Wrong column types, missing fields                                                                                                                                                                  |
| Gap detection              | Missing hours/days in time series                                                                                                                                                                   |
| Outlier detection          | Funding rates outside the **venue cap** (HL: ±4%/hr) = corrupt; inside-cap extremes get a z-score flag, NOT rejection — squeezes are real data liquidation strategies need. OHLC violations (L > H) |
| Staleness                  | Last row older than expected update frequency                                                                                                                                                       |
| Point-in-time verification | No future data leaking into past rows                                                                                                                                                               |
| Integrity                  | Timestamps monotonically increasing, no duplicates                                                                                                                                                  |
| Clock sanity               | Exchange server time vs local clock — alert if divergence > 2s                                                                                                                                      |

**Unit convention (resolves flow #15):** all timestamps UTC, all funding rates stored as **%/hour** (converted at ingest from whatever the venue reports), display-layer converts. US/Eastern sources (FOMC, CME) converted at ingest with DST handled by `zoneinfo`.

> **Gap mitigation (GAP-20):** Every poll cycle runs integrity checks. Catches silent API corruption from exchange changes.

### Data Catalog

Stored in **main ledger** (not a separate DB).

> **Audit note (OE-4):** Three databases = coordination nightmare. All metadata in `firm/ledger.db`. Time-series in DuckDB.

```sql
CREATE TABLE data_catalog (
    dataset_id      TEXT PRIMARY KEY,
    name            TEXT,           -- "pyth_sol_hourly"
    description     TEXT,
    source          TEXT,           -- "pyth_benchmarks_api"
    asset_class     TEXT,           -- "crypto_perp"
    frequency       TEXT,           -- "1h" | "1d" | "tick"
    start_date      TEXT,
    end_date        TEXT,
    update_schedule TEXT,           -- "daily_0200_utc" | "manual"
    duckdb_table    TEXT,           -- table name in flint.duckdb
    schema          TEXT,           -- JSON: same format as required_columns in data_requests
    row_count       INTEGER,
    quality_score   REAL,           -- automated QA score
    quality_notes   TEXT,           -- known issues (e.g. "volume is synthetic on Pyth")
    pit_verified    BOOLEAN,
    last_qa_at      TEXT,
    status          TEXT            -- active | stale | deprecated
);
```

> **Gap mitigation (GAP-16):** `quality_notes` tracks known data issues. Code reviewer cross-references strategy data dependencies against this field. **Hard rule:** Pyth volume columns are marked `backtest_excluded` (synthetic) — any strategy reading them fails Gate 1, not just code review.

### Point-in-Time Universe (listings)

Backtest universes must be drawn point-in-time, not from currently-listed markets (universe-level survivorship bias — HL markets churn, HIP-3 listings come and go):

```sql
CREATE TABLE listings (
    market       TEXT NOT NULL,   -- 'SOL-PERP'
    venue        TEXT NOT NULL,   -- 'hyperliquid'
    listed_at    TEXT NOT NULL,
    delisted_at  TEXT,            -- NULL = still listed
    PRIMARY KEY (market, venue, listed_at)
);
```

Backtests select their universe via `WHERE listed_at <= t AND (delisted_at IS NULL OR delisted_at > t)`.

### Execution-Reference Prices

Pyth candles are **oracle aggregates** — not the price you trade. Signals may use Pyth/Binance; **backtest fills must use Hyperliquid-native data** (HL candles + L2 snapshots collected forward via the info endpoints). The basis between oracle price and HL book is real cost that a 5bps blanket assumption silently hid.

### Crypto-Specific Data Coverage

```mermaid
graph TD
    ROOT["Data Universe"] --- PRICE["Price"]
    ROOT --- DERIV["Derivatives"]
    ROOT --- ONCHAIN["On-Chain"]
    ROOT --- MACRO["Macro"]

    PRICE --- P1["Pyth OHLCV"]
    PRICE --- P2["Binance spot"]
    PRICE --- P3["Hyperliquid mark"]

    DERIV --- D1["Funding rates"]
    DERIV --- D2["Open interest"]
    DERIV --- D3["Liquidations"]
    DERIV --- D4["Orderbook depth"]

    ONCHAIN --- O1["Whale wallets"]
    ONCHAIN --- O2["DEX flows"]
    ONCHAIN --- O3["Protocol TVL"]
    ONCHAIN --- O4["Stablecoin supply"]

    MACRO --- M1["BTC dominance"]
    MACRO --- M2["DXY / rates"]
    MACRO --- M3["Equity correlation"]
    MACRO --- M4["Fear and Greed"]
```

> **Gap mitigation (GAP-10):** Critical feeds (candles, funding) must have ≥2 independent sources. Cross-validate when both available; alert on divergence.

### Sentiment (v2.0: Minimal — Fear & Greed Only)

> **Decision (2026-06-10 audit, cut O2):** the 3-layer sentiment pipeline (10+ sources, FinBERT, Haiku event classification) is **deferred**. Reasons: (a) its output was "hypothesis color," not a signal — 4 build-weeks for prompt context; (b) unbudgeted real costs — X API filtered stream ~$100-200/mo, Glassnode/Nansen/LunarCrush paid tiers could exceed the entire monthly budget; (c) FinBERT doesn't fit the 2GB droplet; (d) it created the sentiment-PIT leak (old flow #14) and an unmodeled prompt-injection surface (adversarial text streams flip LLM decisions — arXiv 2601.13082). The full design is preserved in the **Deferred Subsystems appendix** with these problems noted as entry requirements.
> 
> **Re-add trigger:** a researcher hypothesis that needs a sentiment input AND passes the rest of the gauntlet — i.e., a real `data_request` for it.

What v2.0 ships: the **Fear & Greed index** (Alternative.me REST, free, pre-scored) ingested by Honker cron every 15 minutes into `sentiment_signals`, exposed as one line of regime context.

```sql
CREATE TABLE sentiment_signals (
    timestamp   TEXT NOT NULL,
    source      TEXT NOT NULL,    -- 'fear_greed' (only source at v2.0)
    score       REAL,             -- normalized [-1, +1]
    z_30d       REAL,             -- PIT: computed at insert time from rows <= timestamp, NEVER recomputed
    raw_value   TEXT,             -- JSON: source-specific raw data
    PRIMARY KEY (timestamp, source)
);
```

**PIT rule (binding on any future sentiment source):** z-scores are insert-only, computed from data ≤ timestamp at computation time. No retroactive recompute — a mutable z-score makes point-in-time backtests impossible.

```python
db.scheduler.register("fear_greed", "sentiment_ingest", "*/15 * * * *")
```

Researcher prompt sees: `Fear & Greed: 22 (Extreme Fear), z_30d=-1.8`. That's the whole feature.

The full 3-layer design (retail / institutional / regulatory, FinBERT + Haiku scoring, raw-text retention) lives in the **Deferred Subsystems appendix**, including the per-source **cost column** that was missing from the original (X API stream ~$100-200/mo; Glassnode, Nansen, LunarCrush paid tiers) and the three preconditions any revival must satisfy: PIT insert-only z-scores, raw-text retention window (90d), and sentiment-text treated as untrusted input in the prompt-injection model.

---

## 2. RISK ENGINE

All math. Zero LLM. Three layers.

```mermaid
graph TB
    subgraph L1 ["L1 - Pre-Trade Constraints"]
        POS["Position limit 15% max"]
        CORR["Correlation gate 0.4 hard reject"]
        THEME["Theme concentration max 3"]
        MARGIN["Margin util under 60%"]
        NET["Netting check"]
    end

    subgraph L2 ["L2 - Real-Time Monitoring"]
        CVAR["Portfolio CVaR 99% 1d ES"]
        DD["Drawdown per strategy"]
        SHARPE["Rolling Sharpe 30/60/90d"]
        FUNDING["Funding exposure"]
        STALE["Data staleness"]
        USDC["USDC peg monitor"]
    end

    subgraph L3 ["L3 - Circuit Breakers"]
        LOSS["Daily loss - halt all"]
        MAXDD["Max DD - retire"]
        VENUE["Venue outage - close"]
        LIQ["Liquidation cascade - defensive"]
        HALTN["firm/HALT - stop"]
        PRICESTALE["Stale price - halt pair"]
    end

    L1 -->|"Strategy enters trading"| L2
    L2 -->|"Threshold breached"| L3
```

### Layer 1: Pre-Trade Constraints

| Constraint                  | Metric                                                             | Threshold                                                                                                                        |
| --------------------------- | ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------- |
| Per-strategy position limit | % of portfolio                                                     | Configurable (default 15%)                                                                                                       |
| Per-strategy max notional   | USD value                                                          | Configurable (default $2,000 at bootstrap)                                                                                       |
| **Return correlation gate** | Pairwise corr of daily backtest returns to any live/paper strategy | **> 0.4 = hard reject** (CANONICAL — the single correlation rule, applied at gauntlet entry; same number everywhere in this doc) |
| Theme concentration         | Max strategies per category                                        | Configurable (default 3)                                                                                                         |
| Venue exposure limit        | % portfolio on single venue                                        | Cap portfolio at lockable amount (GAP-0)                                                                                         |
| Margin utilization          | Margin used / available                                            | < 60%                                                                                                                            |
| Position netting check      | Opposing positions same instrument                                 | Alert with operator visibility                                                                                                   |

> **Audit (2026-06-10, cut O4):** factor-attribution R² gate and factor-correlation gate removed — both detect "same underlying bet" at the returns level, which the correlation gate already catches one step later; the R² gate hid a 1-2 week crypto factor-series build. Deferred Subsystems appendix has them. Re-add trigger: >15 active strategies, or a week where >60% of strategies draw down together despite the correlation gate.

> **Gap mitigation (GAP-14):** Opposing positions flagged. Different timeframes may justify it, but operator must see it.

### Layer 2: Real-Time Monitoring

| Monitor               | Metric                                                                | Action                                    |
| --------------------- | --------------------------------------------------------------------- | ----------------------------------------- |
| Portfolio CVaR        | Historical simulation, 99% 1-day ES                                   | Alert if > 5% NAV                         |
| Per-strategy drawdown | Current DD from HWM                                                   | Auto-pause if DD > threshold              |
| Rolling Sharpe        | 30d/60d/90d windows                                                   | Auto-pause if < 0                         |
| Gross/net exposure    | Total long + short / net                                              | Alert if exceeds limits                   |
| Funding rate exposure | Cumulative funding P&L (hourly signed cash flows into margin balance) | Auto-pause if > -2% NAV/month             |
| Liquidation distance  | Distance to computed liq price                                        | Reduce 50% if < 3x 24h ATR                |
| Data staleness        | Freshness of inputs per strategy                                      | Auto-pause if stale > 2x interval         |
| USDC peg              | USDC/USD deviation                                                    | Alert > 0.5%, breaker > 2% (see L3 table) |

### Margin Model (resolves 2026-06-10 audit C6)

- **Isolated margin per position** at launch; **one HL sub-account per strategy** as the book grows (sub-accounts separate both margin AND rate limits). Never cross-margin a multi-strategy book on one wallet — cross margin couples strategies the correlation gate assumed independent; one blowup cascade-liquidates everything.
- Leverage is a parameter the executor **sets explicitly** per position (initial margin = 1/leverage on HL); default 3x, max 5x.
- The Risk Engine computes a deterministic liquidation price per position: `liq_px = f(entry, leverage, maintenance_rate=initial/2, isolated_margin)` and enforces **distance-to-liquidation > 3 × 24h ATR** — more meaningful than a bare maintenance-ratio multiple.
- **Funding is an hourly signed cash flow into the margin balance** (HL settles hourly) — a negative-carry position walks toward its liquidation price at constant mark. Both backtest and live risk model it as a cash flow, not a P&L line item.

> **Audit note (GAP-12):** CVaR replaces VaR. Crypto fat tails make parametric VaR dangerously optimistic. Historical simulation with exponentially weighted observations + forced stressed windows (March 2020, May 2021, FTX collapse).

### Layer 3: Circuit Breakers

Each breaker has **explicit recovery conditions**.

```mermaid
graph LR
    T[Trigger] -->|"immediate"| A["Deterministic Action"]
    A -->|"async"| I["Analyst Investigation"]
    I --> E["Experience Store Update"]

    A -->|"when conditions met"| R{"Recovery Conditions"}
    R -->|"auto"| RESUME[Resume]
    R -->|"human required"| HUMAN["Human Signoff"]

    style T fill:#d63031,color:#fff
    style A fill:#e17055,color:#fff
    style I fill:#6c5ce7,color:#fff
    style RESUME fill:#00b894,color:#fff
    style HUMAN fill:#fdcb6e,color:#000
```

| Priority | Trigger                   | Action                                                                                          | Recovery                                  |
| -------- | ------------------------- | ----------------------------------------------------------------------------------------------- | ----------------------------------------- |
| 1        | `firm/HALT` exists        | Stop everything                                                                                 | Human removes file                        |
| 2        | Portfolio daily loss > 3% | Halt all trading                                                                                | Next calendar day + human un-halt         |
| 3        | Venue outage              | Enter degraded mode: keep trying to flatten via reduce-only IOC with backoff, page continuously | API healthy 1hr + human confirm           |
| 4        | USDC depeg > 2%           | Reduce all positions 50%; > 5% flatten                                                          | Peg within 0.5% for 4hrs + human confirm  |
| 5        | Liquidation cascade       | Defensive mode                                                                                  | OI recovery 5% + funding normal + 4hrs    |
| 6        | Funding spike (> 0.5%/hr) | Reduce exposure 50%                                                                             | Funding within 1σ (30d hourly σ) for 4hrs |
| 7        | Strategy max DD exceeded  | Retire strategy                                                                                 | No auto-recovery (dead)                   |
| 8        | Stale price (> 60s)       | Halt pair                                                                                       | Fresh price received                      |

> **Gap mitigation (GAP-2):** Every breaker has explicit un-trigger conditions. Individually paused strategies require human signoff to re-enable.

**Composition (resolves flow #16):** when multiple breakers co-fire (which IS the real crash scenario), the priority column governs: highest-priority action wins; lower actions are recorded but not executed if contradictory. "Close positions while venue is down" is acknowledged infeasible — that combination resolves to degraded mode (priority 3): a loop that retries flattening with exponential backoff using the **reserved cancel/IOC rate-limit budget** (see Execution Layer), pages the operator every 15 min until flat or human override.

### Latency Assumptions

> **Gap mitigation (GAP-13):**

| Mode          | Check Frequency                       | Rationale                                  |
| ------------- | ------------------------------------- | ------------------------------------------ |
| Paper trading | Per scheduler tick (60s)              | Adequate — not real positions              |
| **Live**      | **Event-driven** (every fill + price) | **Required** — crypto moves 10% in seconds |

The event-driven path is provided by the **Live Risk Event Listener** (Execution Layer, §2b): a websocket consumer on HL price + user-fill channels that evaluates L2/L3 checks on every event and fires breakers via Honker notify + durable stream. The 5-minute `risk_snapshot` cron remains for portfolio-level CVaR and dashboards; the listener handles the latency-critical checks (stale price, liquidation distance, daily loss).

### Position Sizing

```python
# Primary: Volatility targeting
raw_size = target_vol / realized_vol * capital_allocation

# Secondary (only with >= 100 trades of live history): Fractional Kelly
kelly_fraction = capital_allocation.kelly_fraction  # lookup, not hardcoded
odds = avg_win / avg_loss
kelly_size = kelly_fraction * ((odds * win_rate - loss_rate) / odds)

# Executable rounding (resolves 2026-06-10 audit 3.1):
# round to venue size_step; skip deltas below min_order_notional ($10 HL);
# accumulate drift, rebalance when drift > max($10, 0.5% of book).
# Without this, vol-targeting on a small book emits unexecutable $5 deltas,
# realized vol drifts from target, and the paper-live consistency check
# fails for reasons that aren't the strategy's fault.
size = round_to_executable(raw_size, size_step, min_order_notional)
```

**Minimum viable capital per strategy on HL ≈ $1,500-2,500** (rebalance deltas reliably above the $10 floor at 15% position limits). The capital allocator will not fund a strategy below its `min_capital_usd` or below this venue floor.

### Crypto-Perp Specific Risk

| Risk                      | Metric                            | Threshold       | Action                                  |
| ------------------------- | --------------------------------- | --------------- | --------------------------------------- |
| **Funding bleed**         | Cumulative funding P&L            | > -2% NAV/month | Auto-pause                              |
| **Liquidation proximity** | Distance to computed liq price    | < 3x 24h ATR    | Reduce 50%                              |
| **Liquidation cascade**   | OI drop > 10%/1hr + funding spike | Detected        | Defensive mode                          |
| **Basis risk**            | Perp-spot spread                  | > 3σ            | Alert; > 5σ reduce                      |
| **Venue concentration**   | % on single venue                 | 100% currently  | Cap at lockable amount (GAP-0)          |
| **Stale price**           | Last update age                   | > 60s           | Halt pair                               |
| **USDC depeg**            | USD deviation                     | > 2%            | Reduce all 50% (L3 breaker, priority 4) |

> **Gap mitigation (GAP-15/19, updated per GAP-0):** 100% Hyperliquid = single largest operational risk. Mitigation: cap portfolio at lockable amount. **CCXT multi-venue is deferred** (2026-06-10 audit, cut O8) — two weeks of routing/reconciliation work buys protection capped at what's deliberately left on the venue. Re-add trigger: capital at risk on venue > $10k, or concrete HL distress signals.

### Risk Schema

```sql
CREATE TABLE risk_limits (
    limit_id   TEXT PRIMARY KEY,
    scope      TEXT,    -- 'portfolio' | 'strategy' | 'venue'
    metric     TEXT,    -- 'max_drawdown' | 'daily_loss' | 'gross_exposure' | ...
    threshold  REAL,
    action     TEXT,    -- 'alert' | 'pause' | 'reduce_50pct' | 'close' | 'halt_all'
    recovery   TEXT,    -- explicit recovery condition
    enabled    BOOLEAN DEFAULT 1
);

CREATE TABLE risk_snapshots (
    snapshot_id    TEXT PRIMARY KEY,
    timestamp      TEXT,
    portfolio_cvar REAL,    -- 99% 1-day CVaR
    gross_exposure REAL,
    net_exposure   REAL,
    total_funding  REAL,
    margin_util    REAL,
    strategy_count INTEGER,
    usdc_peg       REAL,
    breaches       TEXT     -- JSON array
);

CREATE TABLE drawdown_tracker (
    strategy_id TEXT,  hwm REAL,  current_dd REAL,
    max_dd REAL,  dd_start TEXT,  updated_at TEXT
);

CREATE TABLE circuit_breaker_log (
    event_id      TEXT PRIMARY KEY,
    trigger_type  TEXT,  trigger_value REAL,
    action_taken  TEXT,  triggered_at TEXT,
    resolved_at   TEXT,  resolution TEXT
);
```

> **Gap mitigation (GAP-4):** Analyst investigation gets highest LLM priority. 10% of daily token budget reserved.

---

## 2b. EXECUTION LAYER (Live Trading)

> **New section (2026-06-10 audit).** The original design specified stages and risk checks but never designed the component that actually touches money. Every finding below was a launch blocker: no order state machine, no reconciliation, no rate-limit handling, no deadman beyond a heartbeat ping, generated code running with key access.

### Live Executor: Order State Machine

Every order follows an explicit lifecycle with a **client-generated idempotent order ID persisted BEFORE send**:

```mermaid
stateDiagram-v2
    [*] --> intent: persist order row (cloid generated)
    intent --> sent: API call dispatched
    sent --> acked: exchange ack received
    sent --> unknown: crash/timeout before ack
    acked --> filled
    acked --> partial
    acked --> cancelled
    partial --> filled
    partial --> cancelled
    unknown --> acked: resolved via order-status query
    unknown --> not_found: resolved - safe to retry once
    filled --> [*]
    cancelled --> [*]
```

```sql
CREATE TABLE orders (
    cloid           TEXT PRIMARY KEY,  -- client order ID: SHA256(strategy_id||intent_seq), idempotent
    strategy_id     TEXT NOT NULL,
    market          TEXT NOT NULL,
    side            TEXT NOT NULL,     -- buy | sell
    order_type      TEXT NOT NULL,     -- limit | market | reduce_only_ioc
    size            REAL NOT NULL,
    limit_px        REAL,
    state           TEXT NOT NULL,     -- intent | sent | acked | partial | filled | cancelled | unknown | not_found
    exchange_oid    TEXT,
    filled_size     REAL DEFAULT 0,
    avg_fill_px     REAL,
    fees_paid       REAL DEFAULT 0,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
```

Rules:

1. **Persist `intent` before send.** A crash between persist and send leaves an `intent` row → startup resolver queries the exchange by cloid; not found = never sent = safe to mark `not_found` and (optionally) retry exactly once.
2. **Crash after send, before ack → `unknown`.** Startup resolver MUST resolve every `unknown`/`sent` order against the exchange before any new trading. Never retry an unresolved order — that's the double-position bug.
3. **Rejection taxonomy** — every rejection maps to an action: tick/lot precision → fix and retry once; `post-only would match` → reprice or abort; insufficient margin → abort + alert; reduce-only violation → abort + reconcile.
4. Graceful shutdown **refuses to exit** while any order is in `sent` state (finishes resolution first).

### Position Reconciliation (the missing flow #22)

The DB's belief and the exchange's reality WILL diverge (crash mid-order, missed fill event, manual intervention). Reconciliation is the only cure:

- **On startup** (before any trading) and **every 5 minutes** (risk_snapshot cron): fetch exchange positions + open orders → diff against `capital_allocation`/`orders`.
- Mismatch → halt new orders for affected strategies, write `reconciliation_log` row, page operator if delta > $50 notional.
- The Risk Engine reads reconciled state, never raw ledger belief.

```sql
CREATE TABLE reconciliation_log (
    recon_id     TEXT PRIMARY KEY,
    ts           TEXT NOT NULL,
    market       TEXT,
    ledger_size  REAL,
    exchange_size REAL,
    delta_usd    REAL,
    action       TEXT,    -- none | halted_strategy | paged
    resolved_at  TEXT
);
```

### Rate-Limit Budget Manager (HL-specific, audit C7)

HL limits are **address-based and volume-earned**: 1 request per 1 USDC cumulative volume + 10k initial buffer, then 1 req/10s. A small account with a chatty order manager burns the buffer in under a week — then the risk engine's "event-driven defensive close" has no API capacity.

- Track requests-spent vs volume-earned quota per (sub)account; alert at 50% burn-rate imbalance.
- **One sub-account per strategy** (separate limits + isolated margin — same mechanism solves two problems).
- **Reserve the cancel headroom** (HL grants cancels min(limit+100k, 2×limit)) exclusively for breaker/deadman actions — normal order flow never touches it.
- Market data pulls go through the info endpoints from a non-trading path (or third-party indexer), never the trading address budget.

### Websocket Layer (Live Risk Event Listener)

- Subscribes: HL price feed + user fills + order updates.
- Ping/pong heartbeat; on reconnect: resubscribe + REST snapshot reconciliation of any gap.
- No WS data for > 60s → stale-price breaker fires (halt pair) using the reserved REST budget.
- Every fill event → risk checks (liq distance, daily loss, DD) + `orders` table update + paper-live consistency accumulation.

### 3-Leg Deadman (resolves flow #13 properly)

A heartbeat ping alerts a sleeping human while leveraged positions ride unmanaged. Three legs:

1. **Exchange-side:** HL `scheduleCancel` (native dead man's switch) — executor schedules cancel-all at T+10min and pushes T forward every tick. Process dies → venue cancels all resting orders itself.
2. **External alert:** Healthchecks.io ping every 5 min from the scheduler + a second ping tied to "risk snapshot cron actually ran." Missed ping → push to phone. (External service — does NOT share fate with the host.)
3. **Position policy on fire:** positions ≤ $500 notional may ride until human intervention; above that, the degraded-mode loop (breaker priority 3) flattens via reduce-only IOC using the reserved cancel budget.

### Strategy Code Sandboxing (audit B7)

LLM-generated strategy code executes. Today's design ran it in-process — meaning generated code could read `os.environ` and exfiltrate the wallet key. The Code Reviewer is probabilistic; the process perimeter must be deterministic:

| Control                                          | Implementation                                                                                                                                   |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Static AST denylist (first layer, in pre-flight) | Reject imports/calls: `os`, `sys`, `socket`, `subprocess`, `ctypes`, `importlib`, `open` outside scratch dir, `eval`/`exec`                      |
| Process isolation                                | Strategy code runs in a separate OS user via subprocess; **no environment inheritance** (empty env + whitelisted vars)                           |
| Filesystem                                       | Read-only except a per-run scratch dir                                                                                                           |
| Network                                          | No egress from strategy process. Market data is passed IN as arrays; signals come OUT as a result file. The strategy never talks to the network. |
| Secrets                                          | Exchange keys live only in the executor process. Strategy code structurally cannot reach them.                                                   |

Same sandbox runs Data Agent ETL scripts (egress allowed to whitelisted data hosts only).

### Secrets Design (audit C6/B7)

- **HL API wallet (agent key) only on the droplet** — agent keys can trade but **cannot withdraw by construction**. The funded master wallet's key never touches the droplet (kept in hardware/offline; funding transfers are manual operator actions).
- Doppler injects secrets as env into the **orchestrator/executor processes only** (never the sandbox); fetched at process start; if Doppler is unreachable on restart, processes start in HALT mode and page.
- Rotation: quarterly + immediately on any incident; documented one-page runbook entry.
- Host hardening: SSH key-only, no root login, ufw default-deny inbound (SSH + Tailscale only), fail2ban, unattended-upgrades.

---

## 3. RESEARCH LAYER

### Researcher Prompt Engineering

The researcher prompt is the most important artifact in the system. Everything downstream depends on it producing strategies that can pass the gauntlet.

**v1's prompt (`researcher_flint.md`) is a strong foundation:** 300 lines, exact data inventory, code examples, hard rotation rules, honesty requirements ("honest mediocrity beats dishonest brilliance"). We keep its structure and extend it.

#### Prompt Architecture (Static + Dynamic)

The v2 prompt has two parts:

```
┌─────────────────────────────────────────────────────┐
│ STATIC PORTION (system message, cached)             │
│                                                      │
│ - Agent role and identity                            │
│ - Typed tool definitions and usage patterns          │
│ - Strategy API reference (Flint Strategy class)      │
│ - Data inventory (what exists, what's empty)         │
│ - Submission rules (non-negotiables)                 │
│ - Code template and naming conventions               │
│                                                      │
│ This is the v1 prompt, adapted for SDK tools.        │
│ Versioned as prompts/researcher_v{N}.md              │
│ Changed rarely (monthly review).                     │
│ Cached by Anthropic SDK (90% cost reduction).        │
├─────────────────────────────────────────────────────┤
│ DYNAMIC PORTION (user message, assembled per call)   │
│                                                      │
│ - Research mode (new / variation / combination)      │
│ - Gauntlet calibration (pass rates, common failures) │
│ - Retrieved lessons (K=5 x 3 layers)                │
│ - Forbidden directions (top 10 by relevance)         │
│ - Factor registry summary (what exists already)      │
│ - Regime snapshot (current trend + vol)              │
│ - Research agenda (current priorities)               │
│ - Fear & Greed snapshot (current)                    │
│ - Mode-specific context:                             │
│   - New: full creative freedom within agenda         │
│   - Variation: source strategy + failure mode + fix  │
│   - Combination: 2+ factor candidates + corr matrix  │
│                                                      │
│ Assembled fresh per call by build_agent_call().       │
│ Changes every session.                               │
└─────────────────────────────────────────────────────┘
```

#### What v1 Gets Right (Keep)

| Pattern                                                     | Why it works                                      |
| ----------------------------------------------------------- | ------------------------------------------------- |
| Exact data inventory with row counts                        | Prevents hallucinated data sources                |
| "Read flint's docs first" directive                         | Grounds agent in real API, not training data      |
| Pre-registration of hypothesis before data                  | Prevents p-hacking                                |
| Bridge self-check before submit                             | Forces honesty — agent sees real backtest numbers |
| Hard rotation rules (no theme/market repeat)                | Prevents local optimum trap                       |
| Non-negotiables section                                     | Clear, specific constraints the agent can verify  |
| "When NOT to submit" section                                | Teaches the agent what waste looks like           |
| Real examples of failure ("claimed 1.4, bridge said -0.05") | Calibrates agent expectations                     |

#### What v2 Adds

| Addition                          | Purpose                                                       |
| --------------------------------- | ------------------------------------------------------------- |
| Typed tools replace raw SQL/CLI   | Agent calls `read_lessons()` not `sqlite3 firm/ledger.db ...` |
| Gauntlet calibration block        | Agent knows pass rates, common failures, thresholds           |
| Lesson injection (K=5 x 3 layers) | What works, what fails, why — prescriptive guidance           |
| Forbidden directions              | What NOT to try (with reasons)                                |
| Near-miss examples                | What "almost passing" looks like                              |
| Factor registry                   | What already exists (avoid duplication)                       |
| Regime + Fear & Greed context     | Current market state (trend, vol percentile, Fear & Greed)    |
| Capacity-aware design             | Target strategies viable at launch capital ($1.5-2.5k floor)  |
| Data request in output            | Flag missing data inline, auto-enqueued                       |
| Variation mode with failure fix   | "Failed cost sensitivity. Reduce turnover."                   |

#### How Lessons Reach the Researcher

Lessons aren't just text — they're structured prescriptions that inform specific decisions about what data to use, what features to discard, and what approaches fit current conditions:

```
<lessons type="structural_pattern">
LP-042 [HIGH confidence, 12 strategies]: Funding z-score with basis
adjustment passes gauntlet 3x more often than without.
  PRESCRIPTION: Always adjust for basis before computing funding signals.
  USEFUL DATA: funding rates from 2+ venues needed for basis computation.
  FEATURES TO DISCARD: raw funding rate without venue comparison is noise.
</lessons>

<lessons type="implementation_hazard">
LP-087 [HIGH, 8 strategies]: Strategies using np.mean(closes[-N:])
instead of np.mean(returns[-N:]) always fail stationarity test.
  PRESCRIPTION: Use returns, not price levels, for z-score computation.
</lessons>

<lessons type="regime_condition">
LP-103 [MEDIUM, 4 strategies]: Momentum factors produced negative
Sharpe when vol_percentile > 0.75 in 3/4 attempts.
  PRESCRIPTION: In high-vol regime, avoid pure momentum. Consider
  mean-reversion or funding-based approaches instead.
</lessons>
```

The researcher also reports which lessons it applied (`lessons_applied` in output schema) — this tracks lesson citation rate as a system metric.

#### Market Awareness Block

Every session sees current regime + Fear & Greed — not as a trading signal, but as context for hypothesis design:

```
## Current Market Context
Regime: trend=-0.08 (slightly bearish), vol_percentile=0.72 (elevated)
Fear & Greed: 22 (Extreme Fear), z_30d=-1.8

Implications:
- High vol = strategies must survive wide spreads
- Bearish trend = don't depend on sustained uptrend
- Extreme fear = contrarian setups historically have edge here
```

(The richer 3-layer sentiment context returns with the deferred pipeline — appendix D1.)

#### Capacity-Aware Strategy Design

Strategy profitable with $100K might not work with $1K. Fixed costs per trade eat more at small scale.

```
## Capital Constraints
Effective capital per strategy at launch: ~$1,500-2,500
(venue floor: rebalance deltas must clear Hyperliquid's $10 min order)

Design for small-scale profitability:
- LOW TURNOVER (fewer trades = less cost drag — 1 taker RT/day costs ~69% notional/yr)
- LARGER HOLDING PERIODS (hours to days, not minutes)
- TIGHT-SPREAD MARKETS (SOL-PERP, BTC-PERP — not altcoins)
- Report min_capital_usd and execution_style in submission

Strategies requiring > $10K minimum capital are NOT rejected — they're
tagged for later deployment when capital scales up. But the launch
phase PRIORITIZES strategies viable at small capital.
```

#### Mode-Specific Prompt Sections

**Mode A — New Hypothesis:**

```
You are generating a NEW strategy hypothesis from scratch.

{research_agenda}
{market_awareness_block}
{formatted_lessons}
{formatted_forbidden}
{gauntlet_calibration}
{capital_constraints}

Focus on strategies that:
1. Survive 3x transaction costs (70% of failures)
2. Work in >= 2 regime types (40% of failures)
3. Are profitable at launch capital ($1.5-2.5k per strategy)
4. Use available data. Flag missing data in data_requests.
```

**Mode B — Variation:**

```
You are VARYING an existing near-miss strategy to fix its specific failure.

Source strategy: {strategy_id}
Hypothesis: {original_hypothesis}
Code: {strategy_code_path}

Gauntlet results:
- Mandatory: 5/5 passed. Quality: 1/3 passed (near-miss)
- FAILED: {failed_test} (value: {actual}, threshold: {threshold}, margin: {margin})

Your task: Fix ONLY the failure mode. Do NOT change the core hypothesis.

Suggested approaches for {failed_test} failure:
{mode_specific_suggestions}

Variation budget: {remaining_variations}/5 remaining for this source factor.
```

**Mode C — Combination:**

```
You are COMBINING 2+ existing uncorrelated factors into a composite strategy.

Candidate factors:
{factor_1_summary}
{factor_2_summary}

Correlation between them: {correlation} (below 0.3 = good for combination)

Your task: Build a strategy that uses BOTH signals.
Approaches: signal averaging, conditional (factor1 for entry, factor2 for exit),
regime-switching (factor1 in trending, factor2 in ranging).
```

#### Prompt Versioning

```
prompts/
    researcher_v1.md      # v1 legacy (for reference)
    researcher_v2.md      # v2 static portion
    researcher_v3.md      # after first calibration cycle
    code_reviewer_v1.md
    analyst_v1.md
    data_agent_v1.md
```

Active version stored in `launch_config`:

```sql
INSERT INTO launch_config VALUES ('researcher_prompt_version', 'v2');
INSERT INTO launch_config VALUES ('code_reviewer_prompt_version', 'v1');
```

#### Prompt Change Management

> **Decision (2026-06-10 audit, cut O7):** golden-set A/B harness and canary deployment are **deferred**. At 37 sessions/week, a 20% canary over 48h is 1-2 sessions and a 20-task golden set at a 5-10% base pass rate yields 1-2 expected passes per arm — coin-flip noise. The infrastructure cannot detect what it's built to detect at this scale. **Re-add trigger:** >200 sessions/week.

What v2.0 does instead (sufficient and already specced elsewhere):

1. Prompts git-tracked, numbered (`prompts/researcher_v{N}.md`), active version in `launch_config`
2. Every session records `prompt_version` in its span
3. Weekly yield review: `prompt_version → gauntlet_results` correlation in the yield table
4. Yield drops after a prompt change → manual rollback (one `launch_config` UPDATE)

#### Prompt Anti-Patterns (From v1 Experience)

| Anti-Pattern                      | What happened in v1                                | Fix in v2                                      |
| --------------------------------- | -------------------------------------------------- | ---------------------------------------------- |
| "Be creative" without constraints | Agent generated 728 parameter variants             | Hard cap: 10 pre-registered variants max       |
| No data inventory                 | Agent hallucinated data tables that don't exist    | Exact inventory with row counts in prompt      |
| No bridge self-check              | Agent claimed Sharpe 1.4, reality was -0.05        | Bridge run is mandatory before submit          |
| No rejection context              | Agent repeated same mistakes                       | Lesson injection + forbidden directions        |
| No gauntlet awareness             | Agent didn't know what "passing" requires          | Calibration block with thresholds + pass rates |
| Static prompt for months          | No adaptation to changing market/system state      | Dynamic context assembled per call             |
| One mode for all tasks            | Same approach for new ideas and fixing near-misses | 3 modes with targeted instructions             |

#### Key Principle: The Prompt Is a Product

The researcher prompt is not a one-time artifact. It's a product that gets:

- **Versioned** (git tracked, numbered releases)
- **Measured** (yield metrics per version — the test harness IS production yield)
- **Iterated** (monthly review cycle based on data)
- **Audited** (every session records which version produced which outcome)

Track `prompt_version → gauntlet_results` correlation in system metrics. If a prompt change causes yield to drop, roll back immediately.

### The Research Loop

```mermaid
graph TB
    SCHED[Research Scheduler]

    SCHED -->|select mode| RESEARCHER

    subgraph Researcher Agent
        MA[Mode A - New]
        MB[Mode B - Variation]
        MC[Mode C - Combination]
    end

    RESEARCHER -->|strategy + data requests| TEST

    TEST[Gauntlet + Pre-flight]

    TEST -->|pass| DEPLOY[Deployment]
    TEST -->|near-miss| VARQ[Variation Queue]
    TEST -->|fail| LEARN
    TEST -->|pass but needs capital| DEFER[Factor Registry - Deferred]

    VARQ --> SCHED

    LEARN[Learn Module]
    LEARN -->|lessons + forbidden dirs| SCHED

    LIVE[Live Strategies] -->|health + decay| LEARN

    EXP[Experience Store] -.->|lessons| RESEARCHER
    SENT[Regime + Fear and Greed] -.->|context| RESEARCHER
    FREG[Factor Registry] -.->|existing factors| RESEARCHER
    FORB[Forbidden Directions] -.->|avoid| RESEARCHER
    CAL[Gauntlet Calibration] -.->|pass rates + failures| RESEARCHER

    style SCHED fill:#0984e3,color:#fff
    style TEST fill:#e17055,color:#fff
    style LEARN fill:#00b894,color:#fff
    style DEPLOY fill:#00cec9,color:#fff
    style LIVE fill:#00b894,color:#fff
```

> **Audit note (OE-2):** Replaced MAB with weighted round-robin. Thompson Sampling needs hundreds of observations per arm. At 5-10/week, essentially random for months. Round-robin works from day one.

> **Audit note (OE-5):** One agent, three modes. v1 already has a single researcher. Output schema identical regardless of mode.

> **Audit note (OE-8):** Dropped "evolutionary" framing. This is a research loop with institutional memory.

### Research Scheduler

```sql
CREATE TABLE research_allocation (
    mode        TEXT PRIMARY KEY, -- 'new_hypothesis' | 'variation' | 'combination'
    weight      REAL,            -- 0.0 to 1.0, sum to 1.0
    yield_30d   REAL,            -- pass rate last 30 days
    attempts_30d INTEGER,
    updated_at  TEXT
);
```

**Weight update rule (resolves audit M17 — the MAB's removed job):** weights are recomputed by the operator monthly (not automatically): `weight_m ∝ max(0.1, smoothed_yield_30d_m)`, renormalized — every mode keeps a 0.1 floor so no mode starves. Seed: new 0.5 / variation 0.35 / combination 0.15. The `allocation_updated` event records each change.

### Variation Mode: Mutation Budget

> **Gap mitigation (GAP-6):**

```mermaid
graph TD
    F["Source Factor - near-miss"] --> V1["Variation 1 - structural change"]
    F --> V2["Variation 2"]
    F --> V3["Variation 3"]
    F --> V4["Variation 4"]
    F --> V5["Variation 5"]
    F -->|"budget exhausted"| DONE["Fully Explored"]

    PARAM["Parameter-only changes"] -->|"NOT an LLM task"| OPTUNA["Flint Optuna Optimizer"]

    style DONE fill:#636e72,color:#fff
    style OPTUNA fill:#00b894,color:#fff
```

Rules:

1. Max **5 variations** per source factor → "fully explored"
2. Parameter-only changes → Optuna, not LLM tokens
3. "Variation" = **structural logic change**
4. `source_factor_id` links variations to parent

### Experience Store

From FactorMiner (verified: 3x improvement — 96 vs 32 candidates, 60% vs 20% yield).

```sql
CREATE TABLE experience_store (
    entry_id         TEXT PRIMARY KEY,
    entry_type       TEXT,    -- 'success' | 'failure' | 'near_miss' | 'forbidden'
    category         TEXT,    -- 'momentum' | 'mean_reversion' | 'microstructure'
    hypothesis       TEXT,
    factor_code      TEXT,
    test_results     TEXT,    -- JSON: IC, Sharpe, DD, etc.
    failure_reason   TEXT,
    lesson           TEXT,    -- 2-4 sentences
    source_factor_id TEXT,    -- link to parent if variation/combination
    variation_count  INTEGER DEFAULT 0,
    created_at       TEXT,
    asset            TEXT,
    data_sources     TEXT
);

CREATE TABLE forbidden_directions (
    direction_id  TEXT PRIMARY KEY,
    description   TEXT,    -- "simple SMA crossover on SOL hourly"
    reason        TEXT,    -- "crowded signal, IC < 0.01 in 20 attempts"
    failure_count INTEGER,
    last_attempt  TEXT,
    status        TEXT     -- 'forbidden' | 'retry_after_regime_change'
);
```

### Factor Registry

In **main ledger**. Code files on disk under `firm/factors/`.

```sql
CREATE TABLE factor_registry (
    factor_id    TEXT PRIMARY KEY,
    name         TEXT,
    category     TEXT,
    code_path    TEXT,     -- firm/factors/<category>/<name>.py
    ic_insample  REAL,  ic_oos REAL,  ic_rolling_30d REAL,
    sharpe_oos   REAL,  max_drawdown REAL,
    complexity   INTEGER, -- AST node count
    status       TEXT,    -- 'active' | 'decaying' | 'retired' | 'forbidden'
    created_at   TEXT,  retired_at TEXT,  retire_reason TEXT
);

CREATE TABLE factor_correlations (
    factor_a TEXT, factor_b TEXT, correlation REAL,
    computed_at TEXT,
    PRIMARY KEY (factor_a, factor_b)
);
```

### Novelty Check (Graduated)

**Phase 1:** Correlation-based (signal corr > 0.7 to existing = reject).
**Phase 2 (>20 factors):** Add AST structural novelty (AlphaAgent, KDD 2025).

> **Audit note (OE-3):** AST LCS is O(n²) and LLM-generated code has variable structure for equivalent logic. Correlation catches the same thing cheaper at small scale.

---

## 3b. RESEARCH QUALITY LOOP

v1's core problem: ~90% rejection rate with no feedback (v1 had no gauntlet — rejection came from QSD review + mechanical validation + backtest thresholds, but the black-hole dynamic was the same). Researchers produced the same types of bad strategies repeatedly. Strategies went in, "rejected" came out, nothing was learned.

v2 fixes this with a closed loop between the researcher, gauntlet, and learn module.

### The Problem (Dual-Sided)

```mermaid
graph LR
    BAD_R[Bad Researcher Output] --> GAUNTLET[Gauntlet]
    STRICT_G[Gauntlet Too Strict] --> GAUNTLET
    GAUNTLET --> REJECT[90% Rejection]
    REJECT --> NOTHING[No Feedback]
    NOTHING --> BAD_R
```

**Researcher side:** Generic hypotheses, doesn't know what passes, repeats forbidden directions, doesn't understand crypto microstructure deeply enough.

**Gauntlet side (risk this design must avoid):** thresholds calibrated for equities not crypto, every test a hard gate (fail any one = dead), no distinction between near-miss and garbage, regime-specific strategies killed outright.

**v2 solution:**

```mermaid
graph LR
    LESSONS[Lessons + Calibration] --> R[Researcher]
    SENT[Sentiment + Regime] --> R
    R --> PRE[Pre-flight Check]
    PRE --> GAUNTLET[Tiered Gauntlet]
    GAUNTLET -->|near-miss| VAR[Variation Queue]
    GAUNTLET -->|garbage| LEARN[Learn]
    GAUNTLET -->|pass| DEPLOY[Deploy]
    VAR --> R
    LEARN -->|forbidden dirs + lessons| R
```

### Fix 1: Pre-Flight Sanity Check (Before Gauntlet)

Cheap deterministic checks that catch obviously-bad strategies before wasting a full backtest. Run in < 1 second.

| Check                        | Catches                                                                                                   | Cost                 |
| ---------------------------- | --------------------------------------------------------------------------------------------------------- | -------------------- |
| Code compiles and runs       | Syntax errors, import failures                                                                            | ~0.1s                |
| Signal is non-constant       | Strategy that outputs the same value for every bar                                                        | ~0.1s                |
| Signal has reasonable range  | Unbounded values, NaN, inf                                                                                | ~0.1s                |
| Correct data tables accessed | Strategy reads from tables that exist in catalog                                                          | ~0.1s                |
| Preliminary Sharpe > 0.3     | Obviously unprofitable before full backtest                                                               | ~2s (quick backtest) |
| No forbidden direction match | Exact theme/market match + keyword overlap vs `forbidden_directions` (embedding similarity deferred — D5) | ~0.5s                |

**Contract (resolves audit M13):** pre-flight executes **synchronously inside the `submit_strategy` tool**. A failure returns as a structured tool result (`{"preflight": "failed", "check": "...", "detail": "..."}`) within the same agent session's tool-use loop — the researcher fixes and resubmits without a new dispatch cycle. Bound: **max 2 resubmits per session**, then the session ends and the failure is logged. (This is how "same-session feedback" coexists with one-shot sessions: the session IS one SDK call, the loop happens inside its tool turns.) Expected waste reduction 30-50% — instrumented via `preflight_failures` count per session, verified in Phase 1.

### Fix 2: Gauntlet Feedback Report (Not Just Pass/Fail)

Every gauntlet run produces a **detailed scorecard**, not a binary result.

```sql
CREATE TABLE gauntlet_results (
    strategy_id     TEXT NOT NULL,
    run_id          TEXT NOT NULL,   -- re-runs allowed: recalibration, data refresh, regression
    PRIMARY KEY (strategy_id, run_id),
    -- Per-test results with margins
    oos_sharpe      REAL,    -- actual value
    oos_sharpe_pass BOOLEAN, -- vs threshold
    oos_sharpe_margin REAL,  -- distance from threshold (positive = passed by this much)

    monte_carlo_p   REAL,
    monte_carlo_pass BOOLEAN,

    max_drawdown    REAL,
    max_dd_pass     BOOLEAN,

    profit_factor   REAL,
    pf_pass         BOOLEAN,

    cost_sens_sharpe REAL,   -- Sharpe at 3x costs
    cost_sens_pass   BOOLEAN,

    book_corr       REAL,
    book_corr_pass   BOOLEAN,

    regime_score    REAL,    -- fraction of regimes profitable
    regime_pass     BOOLEAN,

    stationarity_p  REAL,
    stationarity_pass BOOLEAN,

    deflated_sharpe_p REAL,  -- DSR p-value with firm-wide cumulative trial count as N
    dsr_pass        BOOLEAN,

    complexity      INTEGER,
    complexity_pass  BOOLEAN,

    annualized_cost_drag REAL, -- first-class output: fee+spread drag at declared execution_style

    -- Aggregate
    mandatory_passed INTEGER, -- out of 5
    quality_passed   INTEGER, -- out of 3
    tests_passed    INTEGER, -- out of 9 (book_corr recorded above but it's the pre-gate, not a counted test)
    overall_pass    BOOLEAN, -- mandatory 5/5 AND quality >= 2/3
    nearest_miss    TEXT,    -- which test was closest to passing
    nearest_margin  REAL,   -- how far from threshold
    classification  TEXT,   -- 'garbage' | 'weak' | 'near_miss' | 'pass'
    created_at      TEXT
);
```

**Classification logic (CANONICAL — stated in tier terms; Section 4's tier table defines the tiers):**

| Classification | Criteria                                                                                    | Action                                                                    |
| -------------- | ------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| **Garbage**    | Mandatory passed < 3/5 OR OOS Sharpe < 0.2                                                  | Learn: extract structural lesson. Don't vary.                             |
| **Weak**       | Mandatory passed 3-4/5 (failing margin ≤ -0.15)                                             | Learn: extract lesson. Low priority for variation.                        |
| **Near-miss**  | (Mandatory 4/5 with the single failing margin > -0.15) OR (mandatory 5/5 AND quality < 2/3) | Learn + **auto-queue for variation mode.** This hypothesis has potential. |
| **Pass**       | Mandatory 5/5 AND quality ≥ 2/3                                                             | Proceed to code review. Bonus-tier failures attach flags, never kill.     |

A near-miss is still **rejected from deployment** — near-miss is a routing decision (variation queue), not a softer pass. A strategy one small margin away on cost sensitivity is exactly the variation pipeline's best input.

Near-misses are the most valuable output of the gauntlet. A strategy with Sharpe 0.72 (threshold 0.8, margin -0.08 — its only mandatory failure) and profit factor 1.48 (quality tier, 1.5 threshold) is two small improvements away from passing. The variation pipeline targets exactly these.

### Fix 3: Researcher Calibration

Inject gauntlet awareness into the researcher prompt. The researcher should know:

1. **What the thresholds are** — exact numbers for every test, stated in tier terms
2. **What recent pass rates look like** — "Last 30 strategies: 2 passed, 8 near-misses, 20 garbage"
3. **What the common failure modes are** — "70% fail on cost sensitivity, 40% fail on regime robustness"
4. **What near-misses looked like** — "Strategy X passed Sharpe 0.85 but failed cost sensitivity by a small margin. Strategy Y had Sharpe 1.1 but failed regime test."

```python
def build_calibration_context():
    """Build gauntlet awareness context for researcher prompt."""
    recent = db.execute("""
        SELECT classification, COUNT(*) as cnt,
               AVG(oos_sharpe) as avg_sharpe,
               AVG(tests_passed) as avg_tests
        FROM gauntlet_results
        WHERE created_at > datetime('now', '-30 days')
        GROUP BY classification
    """).fetchall()

    failure_modes = db.execute("""
        SELECT
            SUM(CASE WHEN NOT oos_sharpe_pass THEN 1 ELSE 0 END) as sharpe_fails,
            SUM(CASE WHEN NOT cost_sens_pass THEN 1 ELSE 0 END) as cost_fails,
            SUM(CASE WHEN NOT regime_pass THEN 1 ELSE 0 END) as regime_fails,
            SUM(CASE WHEN NOT stationarity_pass THEN 1 ELSE 0 END) as stat_fails,
            COUNT(*) as total
        FROM gauntlet_results
        WHERE created_at > datetime('now', '-30 days')
          AND NOT overall_pass
    """).fetchone()

    near_misses = db.execute("""
        SELECT strategy_id, oos_sharpe, nearest_miss, nearest_margin
        FROM gauntlet_results
        WHERE classification = 'near_miss'
          AND created_at > datetime('now', '-30 days')
        ORDER BY nearest_margin DESC
        LIMIT 3
    """).fetchall()

    return format_calibration(recent, failure_modes, near_misses)
```

Injected into researcher prompt as:

```
## Gauntlet Calibration (last 30 days)
- Pass rate: 7% (2/30)
- Near-miss rate: 27% (8/30)
- Average OOS Sharpe of submitted strategies: 0.45 (threshold: 0.8)
- Most common failure: cost sensitivity (70% of failures)
- Second most common: regime robustness (40%)

### Recent near-misses worth studying:
- Strategy X: Sharpe 0.85 (passed), failed cost sensitivity by margin -0.12 (its only mandatory miss)
- Strategy Y: Sharpe 0.92, failed regime test (quality tier — profitable in 1/3 terciles only)

### Gauntlet thresholds (tiered):
MANDATORY — fail any = rejected:
1. OOS Sharpe > 0.8 per fold (NET of the full fee model — taker 4.5bps/maker 1.5bps + spread + impact at your declared execution_style)
2. Monte Carlo permutation p < 0.05
3. Max drawdown < 20%
4. Profitable at 3x modeled costs
5. Deflated Sharpe p < 0.05 (corrected for every strategy this firm has ever tried)

QUALITY — must pass 2 of 3 (near-misses here go to variation):
6. Profit factor > 1.5
7. Regime robustness: profitable in >= 2/3 vol-percentile terciles of the backtest window
8. Signal stationarity (ADF)

BONUS — flags, never kill:
9. Correlation to live book (> 0.4 is checked EARLIER as a hard pre-gate — by the time you're here it passed)
10. AST complexity < 120 nodes (flag if over; simpler generalizes better)

Cost reality: one taker round-trip/day on HL = ~69% notional/year drag at full size.
LOW TURNOVER IS NOT OPTIONAL. Declare execution_style honestly — the backtest simulates it.

Focus on: strategies robust to high transaction costs and multiple regimes.
```

### Fix 4: Adaptive Gauntlet Thresholds

If pass rate is 0% for 60 days, the gauntlet might be wrong, not the researcher. Track and adjust.

```sql
CREATE TABLE gauntlet_calibration (
    metric          TEXT PRIMARY KEY,
    threshold       REAL,
    pass_rate_30d   REAL,     -- what % pass this specific test
    avg_margin_30d  REAL,     -- average distance from threshold (negative = failing)
    last_adjusted   TEXT,
    adjustment_reason TEXT
);
```

**Automatic threshold review triggers:**

| Condition                                | Action                                                             |
| ---------------------------------------- | ------------------------------------------------------------------ |
| Overall pass rate < 2% for 60 days       | Alert operator: "Gauntlet may be too strict. Review thresholds."   |
| Single test has 0% pass rate for 30 days | Flag that test. Is the threshold wrong for crypto?                 |
| Near-miss rate > 40%                     | Thresholds might be slightly too tight. Consider softening by 10%. |
| Pass rate > 30%                          | Thresholds might be too loose. Tighten to maintain selectivity.    |

**Thresholds are NEVER adjusted automatically.** The system flags and the operator decides. Automatic adjustment would create a feedback loop where the gauntlet relaxes to let garbage through.

### Fix 5: Tiered Tests (CANONICAL pass criterion)

Not all tests are equally important. A strategy that fails complexity but passes everything else is fundamentally different from one that fails OOS Sharpe.

| Tier                            | Tests                                                                                      | Rule                                     |
| ------------------------------- | ------------------------------------------------------------------------------------------ | ---------------------------------------- |
| **Mandatory** (must pass ALL 5) | OOS Sharpe (net of fees), Monte Carlo, Max Drawdown, Cost Sensitivity, **Deflated Sharpe** | Fail any = rejected                      |
| **Quality** (must pass 2/3)     | Profit Factor, Regime Robustness, Stationarity                                             | Near-misses here go to variation         |
| **Bonus** (informational)       | Complexity (AST < 120)                                                                     | Flags, not gates. Inform but don't kill. |

**Pass = mandatory 5/5 AND quality ≥ 2/3.** This is THE pass criterion — Gate 2, the classification table, Section 4's diagram, and the researcher calibration block all state this same rule (audit C4 found three incompatible definitions; this one governs).

Note on book correlation: it is NOT in these tiers — it's a **hard pre-gate at gauntlet entry** (>0.4 = reject before any test runs, Risk Engine L1). Cheaper to check first, and monoculture is non-negotiable.

A regime-specific strategy (profitable in only 1/3 terciles) can still pass via the 2-of-3 quality rule if it has strong net Sharpe, Monte Carlo + DSR significance, low drawdown, and survives cost sensitivity. It gets a flag: "regime-specific — monitor closely."

### Fix 6: Near-Miss Auto-Variation Pipeline

```mermaid
graph LR
    GAUNTLET[Gauntlet] -->|near-miss| CLASSIFY{Classify Failure}
    CLASSIFY -->|cost sensitivity| VAR_COST[Vary: reduce turnover or widen entry]
    CLASSIFY -->|regime| VAR_REGIME[Vary: add regime filter or adaptive params]
    CLASSIFY -->|stationarity| VAR_STAT[Vary: use returns instead of levels]
    CLASSIFY -->|profit factor| VAR_PF[Vary: tighten stop-loss or improve entry]

    VAR_COST --> QUEUE[Variation Queue]
    VAR_REGIME --> QUEUE
    VAR_STAT --> QUEUE
    VAR_PF --> QUEUE
    QUEUE --> RESEARCHER[Researcher - Variation Mode]
```

The variation prompt includes the SPECIFIC failure mode:

```
## Variation Task
Source strategy: {strategy_id}
Classification: near_miss (mandatory 4/5 — single failure: cost sensitivity, margin -0.07)

FAILED TEST: Cost sensitivity
- Sharpe at 1x costs: 1.12 (strategy vol 8%, gross return ~9.8%/yr)
- Sharpe at 3x costs: -0.07 (threshold: > 0)
- Root cause: hourly rebalancing → turnover ~3,400% annualized (34x notional).
  At 14bps/round-trip (1x model) that's 4.8%/yr drag; at 3x it's 14.3%/yr —
  the entire gross return and then some.

Your task: Modify this strategy to REDUCE TURNOVER while preserving the core signal.
Approaches to try:
- Widen entry/exit thresholds
- Add a holding period minimum
- Smooth the signal with an EMA
- Reduce rebalance frequency

Do NOT change the fundamental hypothesis. Only modify execution to reduce costs.
```

### Fix 7: Learning That Actually Compounds

The Learn module (Section 6) extracts lessons from ALL outcomes. But for the yield problem specifically, these lessons matter most:

**From garbage (mandatory < 3/5):** "What structural patterns produce garbage?" → forbidden directions.

**From near-misses:** "What's the smallest change that would flip this from fail to pass?" → targeted variation hypotheses.

**From passes:** "What do all passing strategies have in common?" → positive patterns to emphasize.

**Meta-learning (every 50 strategies):** "Is the pass rate improving? Which research modes produce the best yield? Which failure modes are decreasing?"

### Yield Tracking

```sql
CREATE TABLE yield_metrics (
    week            TEXT,
    mode            TEXT,    -- 'new_hypothesis' | 'variation' | 'combination'
    submitted       INTEGER,
    garbage         INTEGER,
    weak            INTEGER,
    near_miss       INTEGER,
    passed          INTEGER,
    pass_rate       REAL,
    near_miss_rate  REAL,
    avg_sharpe      REAL,
    avg_tests_passed REAL,
    PRIMARY KEY (week, mode)
);
```

Track weekly. The system IS learning if:

- Pass rate increases over time
- Near-miss rate increases (strategies getting closer)
- Average Sharpe of submissions increases
- Garbage rate decreases
- Forbidden direction hit rate decreases (fewer repeated mistakes)

---

## 4. DEPLOYMENT LAYER

### Statistical Gauntlet

Pre-gate (before any test runs): **book correlation > 0.4 with any live/paper strategy = hard reject** (Risk Engine L1 — the canonical correlation rule).

```mermaid
graph TB
    IN["Strategy Candidate"] --> PRE{"Pre-gate: book corr > 0.4?"}
    PRE -->|"yes"| REJECT["Reject - monoculture"]
    PRE -->|"no"| MAND["Mandatory tier: 5 tests, fail any = rejected"]
    MAND -->|"5/5"| QUAL["Quality tier: 3 tests, pass 2/3"]
    MAND -->|"fail"| CLASS["Classify: garbage / weak / near-miss"]
    QUAL -->|">= 2/3"| BONUS["Bonus flags attached"]
    QUAL -->|"< 2/3"| CLASS
    BONUS --> OUT["Code Review"]
    CLASS --> LEARN["Learn Stage / Variation Queue"]

    style OUT fill:#00b894,color:#fff
    style LEARN fill:#e17055,color:#fff
```

> **Audit notes:** OE-3 reduced 15 → 9 tests; 2026-06-10 audit restructured into tiers (resolving the three contradictory pass definitions) and promoted **Deflated Sharpe to mandatory** — a firm generating 30-100 hypotheses/week IS a multiple-testing machine; per-strategy Monte Carlo does not correct for selection across strategies (Bailey/López de Prado: this is where auto-generated strategy factories die). DSR uses the **firm-wide cumulative trial count** (every gauntlet run ever) as N.

#### Backtest Cost Model (load-bearing — audit B2)

Every backtest, paper fill, and gauntlet test uses the full cost model. **No blanket "5bps" anywhere** — the old assumption was below HL's taker fee alone.

```
cost_per_fill = fee + half_spread + impact(size, depth)
  fee        = from fee_schedule table (HL base tier: taker 0.045%, maker 0.015%, on full notional)
  half_spread= from HL L2 reference data per market
  impact     = size-dependent, from L2 depth (negligible at bootstrap sizes, modeled anyway)
funding      = historical hourly signed series applied at actual settlement boundaries,
               as cash flow into margin balance
```

```sql
CREATE TABLE fee_schedule (
    venue       TEXT NOT NULL,
    tier        TEXT NOT NULL,    -- 'base' (account never leaves it at bootstrap)
    taker_bps   REAL NOT NULL,    -- 4.5
    maker_bps   REAL NOT NULL,    -- 1.5
    effective_from TEXT NOT NULL, -- versioned: fee changes are data, not code edits
    PRIMARY KEY (venue, tier, effective_from)
);
```

- Strategies **declare `execution_style`** (maker/taker/mixed) in their submission; the simulator models the declared style — at base tier maker-vs-taker is 6bps/round-trip, often the entire edge.
- The gauntlet reports **`annualized_cost_drag`** as a first-class number next to Sharpe.
- Reference math the researcher prompt carries: 1 taker round-trip/day ≈ 69% notional/yr ≈ 3.5 Sharpe drag at 20% vol. 1/week ≈ 9.9%/yr ≈ 0.5 Sharpe.

#### Tiered Tests (canonical — same rule as §3b Fix 5)

| Tier          | #   | Test                                                              | Threshold                                                             | Why                          |
| ------------- | --- | ----------------------------------------------------------------- | --------------------------------------------------------------------- | ---------------------------- |
| Mandatory     | 1   | OOS Sharpe (purged walk-forward, K=3, **net of full cost model**) | > 0.8 per fold                                                        | Core quality gate            |
| Mandatory     | 2   | Monte Carlo permutation                                           | p < 0.05 (1000 shuffles)                                              | Is Sharpe real or random?    |
| Mandatory     | 3   | Max drawdown                                                      | < 20%                                                                 | Safety                       |
| Mandatory     | 4   | Transaction cost sensitivity                                      | Profitable at **3x** modeled costs                                    | Volatility-regime slippage   |
| Mandatory     | 5   | **Deflated Sharpe** (firm-wide trial count)                       | p < 0.05                                                              | Multiple-testing correction  |
| Quality (2/3) | 6   | Profit factor                                                     | > 1.5                                                                 | Wins > losses                |
| Quality (2/3) | 7   | Regime robustness                                                 | Profitable in ≥2/3 **vol-percentile terciles** of the backtest window | Not a bull-only artifact     |
| Quality (2/3) | 8   | Signal stationarity (ADF)                                         | Stationary series                                                     | Catches nonsensical factors  |
| Bonus (flag)  | 9   | Complexity check                                                  | AST nodes < 120                                                       | Simpler = generalizes better |

> **Regime discretization (resolves audit C5/C3):** Section 5's regime signals are continuous by design (OE-6). Test #7 uses a **test-only discretization**: split the backtest window into terciles by `vol_percentile`; profitable in ≥2 of 3. This is a deliberate, documented bucketing for one test — not a return to discrete regime states.

> **Gap mitigation (GAP-7):** Test #8 catches math nonsense like z-scores of price levels (non-stationary).

#### Graduated Tests (activate when justified)

| Test                   | Activate When               | Threshold        |
| ---------------------- | --------------------------- | ---------------- |
| CSCV (PBO)             | Data > 5 years              | PBO < 0.40       |
| AST structural novelty | Registry > 20 factors       | Similarity < 0.8 |
| IC decay half-life     | Crypto threshold calibrated | TBD              |
| Factor Rank-IC         | IC pipeline built           | > 0.02 mean      |

#### Capacity Check (Tag, Not Gate)

After gauntlet pass, check if strategy is viable at currently allocatable capital. Don't reject — tag and defer.

| Capital available per strategy                                                | Eligible Strategies                 |
| ----------------------------------------------------------------------------- | ----------------------------------- |
| $1,500-2,500 (HL venue floor — rebalance deltas must clear the $10 min order) | Low-turnover, tight-spread only     |
| $2,500-10K                                                                    | Most strategies                     |
| $10K+                                                                         | All, including capacity-constrained |

Strategies requiring more capital than the allocator can currently fund enter the **factor registry tagged with `min_capital_usd`**, status `deferred`. The capital allocator re-evaluates deferred strategies whenever capital frees up (retirement, demotion) or grows — **deferred → paper is a real transition**, not a dead end. This is the "strategy incubator" — no research is wasted, just deferred.

### Code Review (LLM)

Only gauntlet survivors. **Code review, not market review.**

| Check                        | Description                                                                                                                                                                          |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Look-ahead bias              | Code accesses future data?                                                                                                                                                           |
| Survivorship bias            | Assumes assets existed throughout? (cross-ref `listings` PIT table)                                                                                                                  |
| Implementation ↔ hypothesis  | Code matches stated thesis?                                                                                                                                                          |
| Data snooping                | Peeked at test period?                                                                                                                                                               |
| Data dependency audit        | Cross-ref `quality_notes` in catalog (Pyth volume = automatic fail)                                                                                                                  |
| Execution safety (checklist) | Bounded position sizes? Reduce-only where claimed? No state mutated outside signal output? Turnover consistent with declared execution_style? Handles missing data without crashing? |

**Acceptance criterion (the highest-stakes LLM gate needs an efficacy measure):** a seeded-bug benchmark — 10 strategies with known injected look-ahead/leakage bugs, run quarterly; detection rate tracked in system_metrics. Reviewer below 8/10 → prompt revision before next live promotion.

### Strategy Lifecycle (2-Stage Ramp)

> **Audit (2026-06-10, cut O9 + blocker B4):** the 4-stage ramp (micro/small/full) is collapsed to **paper → live**. At bootstrap capital, micro/small/full distinguished a $50 from a $500 position — process weight with no information gain — and the full path (3.5-7.5 months) exceeded the doc's own alpha-lifetime example (~4 months). Critically, the old design auto-promoted paper→micro_live, putting **first real money behind no human gate**, contradicting the LLM-boundary section and v1's invariant. Now: **every entry to live requires human signoff. No real dollar moves without it.** Within live, the inverse-ramp formula does the granular risk work the extra stages pretended to. Re-add trigger for staged ramp: capital > $25k, where stage statistics become meaningful.

```mermaid
stateDiagram-v2
    [*] --> submitted
    submitted --> gauntlet
    gauntlet --> rejected
    gauntlet --> code_review
    gauntlet --> deferred
    code_review --> rejected
    code_review --> paper
    deferred --> paper: capital frees up / scales
    paper --> retired: paper kill
    paper --> live: HUMAN SIGNOFF
    live --> paused: auto-pause triggers
    paused --> live: human signoff
    paused --> retired
    live --> retired: max DD / decay

    rejected --> learn
    retired --> learn
    paper --> learn
    live --> learn
    learn --> [*]
```

Notes on the lifecycle:

- **Every stage feeds Learn** — not just rejected/retired. Live strategies continuously generate lessons.
- **`deferred → paper`** is a real transition (capital allocator re-evaluates on every free-up/scale-up).
- **`paused`** is a real state (audit H4): entered on auto-pause triggers (rolling Sharpe < 0, funding bleed > -2% NAV/mo, data staleness); exit requires human signoff. A paused strategy holds no positions but keeps its allocation reserved for 30 days, then demotes to retired.
- **Demotion within live = inverse ramp** (size changes, not state changes). State only changes at pause/retire.

### Launch Modes

| Mode           | Flag           | Max Stage | Use Case                                                      |
| -------------- | -------------- | --------- | ------------------------------------------------------------- |
| **Paper Only** | `--paper-only` | paper     | Default. Validate pipeline.                                   |
| **Live**       | `--live`       | live      | Real money. Every strategy's entry individually human-signed. |

**Paper Only is the default.** Real money requires explicit opt-in AND per-strategy signoff.

### Paper Trading = Testnet API (resolves flow #12 + audit C10)

`live_simulated` is deleted. Instead, **paper trading runs against the Hyperliquid testnet with real API order placement** — real order lifecycle, real rejections, real rate-limit semantics, zero capital. This catches the API/fill-realism issues the old "live_simulated buffer" was invented for, one stage earlier and for free.

Paper fill model (specified, not assumed):

| Order type | Fill rule                                                                                               |
| ---------- | ------------------------------------------------------------------------------------------------------- |
| Market     | Fills at next-tick best bid/ask from HL L2 reference ± modeled impact — never at mark/oracle price      |
| Limit      | Fills only when the book **trades through** the level (no queue-position credit — conservative)         |
| All fills  | Pay the `fee_schedule` rate for the declared execution_style; hourly funding applied from the live feed |

### Capital Ramp (paper → live, formula-governed)

```mermaid
graph LR
    P[Paper - testnet] -->|30d AND 30+ trades AND Sharpe > 0.8 AND human signoff| L[Live - starts at 25% target]
    L -->|"90d live, slippage within 2x model, PSR(0) > 0.90"| FULLSIZE[100% target size]
    L -->|inverse ramp on DD| L
    L -->|DD 20%| HALT[Halt + Analyst post-mortem]

    style P fill:#636e72,color:#fff
    style FULLSIZE fill:#00b894,color:#fff
    style HALT fill:#d63031,color:#fff
```

| Stage     | Min Duration                                                                                                                                | Capital                                                                                                                     | Kelly                                                                          | Exit criteria                                 |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ | --------------------------------------------- |
| **Paper** | **30 days AND 30+ trades** (14-day Sharpe is statistical noise — SE ≈ 0.27 at n=14; the old gate was the weakest guard on first real money) | $0                                                                                                                          | N/A                                                                            | Sharpe > 0.8 → eligible for signoff           |
| **Live**  | Ongoing                                                                                                                                     | Starts at 25% of target; scales to 100% after 90 days live + slippage within 2x model + PSR(0) > 0.90 over ≥ 30 live trades | 0.25 fixed until 100 live trades, then per `capital_allocation.kelly_fraction` | Inverse ramp governs size; max DD 20% retires |

### Inverse Ramp (Drawdown-Based Scaling)

Based on Ed Thorp's approach. Capital automatically reduces on drawdown. **The formula governs — the table and the diagram above both show its output, nothing else.**

`live_size = target_size * max(0.1, 1.0 - drawdown / 0.20)`   (drawdown measured from all-time live HWM)

| DD from HWM | Formula Result | Action                    |
| ----------- | -------------- | ------------------------- |
| 5%          | 75%            | Reduce to 75%             |
| 10%         | 50%            | Reduce to 50%             |
| 15%         | 25%            | Reduce to 25%             |
| 20%         | 10% (floor)    | Halt, Analyst post-mortem |

**Ratchet behavior:** sizing ratchets DOWN immediately but does NOT snap back intraday. Recovery requires: DD recovers to 50% of peak-to-trough + rolling 30d Sharpe > 0 + human signoff. This prevents whipsaw resizing into a falling market.

### Paper-to-Live Consistency Check

| Check             | Threshold                | Why                               |
| ----------------- | ------------------------ | --------------------------------- |
| Slippage vs model | Within 2x assumed costs  | 3x = strategy too optimistic      |
| Fill rate         | > 95% of intended trades | Missed trades invalidate backtest |
| Funding drag      | Within 1% of modeled     | Funding silently eats alpha       |
| Order latency     | Within 5s of signal      | Stale signals degrade edge        |

### Launch Mode Schema

```sql
CREATE TABLE launch_config (
    config_key TEXT PRIMARY KEY,
    value      TEXT
);
-- Default: INSERT INTO launch_config VALUES ('launch_mode', 'paper_only');

CREATE TABLE capital_allocation (
    strategy_id     TEXT PRIMARY KEY,
    stage           TEXT,    -- 'paper' | 'live' | 'paused' | 'deferred'
    target_pct      REAL,    -- target % of portfolio (allocator enforces sum <= 100%)
    current_pct     REAL,    -- actual % (inverse ramp output)
    kelly_fraction  REAL,    -- 0.25 until 100 live trades
    sub_account     TEXT,    -- HL sub-account (isolated margin + separate rate limits)
    promoted_at     TEXT,
    signoff_by      TEXT,    -- human who signed the live promotion
    trade_count     INTEGER, -- trades since entering stage
    live_hwm        REAL     -- all-time live HWM for inverse ramp
);
```

### Capital Allocator (resolves flow #11 — the missing money-path component)

Deterministic component that owns the answer to "who gets capital":

1. **Invariant: Σ target_pct ≤ 100%** and projected margin utilization < 60% (margin-aware — positions share nothing across sub-accounts, but the portfolio total is still bounded). Enforced on every promotion, checked by a property test.
2. **Promotion request when book is full → strategy waits in `deferred`** (this also kills the parallel-researcher concentration race, flow #4 — admission is serialized through the allocator).
3. **Funding floor:** never fund below max(strategy.min_capital_usd, $1,500 venue floor).
4. **Rebalancing on retire/demote:** freed capital first tops up under-target live strategies (by yield rank), then funds the best deferred candidate.
5. All allocator decisions logged as events; operator can override via `kub allocation adjust`.

---

## 5. REGIME SIGNALS

> **Audit note (OE-6):** Replaced 5 discrete buckets with 2 continuous metrics. Regimes are multi-dimensional — discrete buckets create arbitrary boundaries.

```mermaid
graph LR
    BTC[BTC Price History] --> TREND[Trend Signal - 30d return]
    BTC --> VOL[Vol Signal - 30d percentile vs 1y]

    TREND --> SIZE["Position Sizing Multiplier"]
    VOL --> SIZE
    VOL --> PROMO["Promotion Thresholds"]
    TREND --> RESEARCH["Research Weighting"]

    SIZE --> PORTFOLIO[Portfolio]

    style TREND fill:#0984e3,color:#fff
    style VOL fill:#e17055,color:#fff
```

```python
trend = btc_close_today / btc_close_30d_ago - 1.0
vol_percentile = percentile_rank(realized_vol_30d, vol_history_1y)
sizing_multiplier = max(0.3, 1.0 - vol_percentile * 0.7)
```

| Component          | Effect                                                      |
| ------------------ | ----------------------------------------------------------- |
| Position sizing    | `max(0.3, 1.0 - vol_percentile * 0.7)` — high vol → smaller |
| Promotion rules    | vol_percentile > 0.8 → require higher paper Sharpe          |
| Research scheduler | trend < -0.2 → weight toward mean-reversion                 |
| Factor registry    | Tag factors with per-regime-quartile performance            |

**Liquidation cascade** is a **circuit breaker** (Risk Engine L3), not a regime.

```sql
CREATE TABLE regime_snapshots (
    snapshot_id TEXT PRIMARY KEY, timestamp TEXT,
    trend_signal REAL, vol_percentile REAL,
    sizing_mult REAL, notes TEXT
);
```

---

## 6. LEARN MODULE

Every strategy outcome — rejection, failure, success, decay — is a learning opportunity. The Learn module extracts structured lessons from ALL stages, stores them with decay and relevance scoring, and injects them into future research prompts. This is the feedback loop that compounds intelligence.

Research basis: ExpeL (arXiv 2308.10144, AAAI 2024) contrastive comparison of success+failure trajectories to extract discriminative insights. FactorMiner 3x yield with experience memory (60% vs 20% high-quality candidate rate, arXiv 2602.14670). FinMem K=5 optimal for risk-adjusted stability (lowest drawdown 12.57%, though K=10 has higher raw returns; arXiv 2311.13743). FinCon belief updates → 113.84% cumulative return vs 28.43% without (Table 5 ablation, NeurIPS 2024). (ADWIN/BOCPD drift research underpins the deferred D4 ensemble, not anything shipping in v2.0.)

### Every Outcome Teaches Something

```mermaid
graph TB
    GR[Gauntlet Rejection] --> EXT[Lesson Extraction]
    CRF[Code Review Failure] --> EXT
    PTF[Paper Failure] --> EXT
    LF[Live Failure] --> EXT
    LS[Live Success] -->|continuous| EXT
    RET[Retired - Alpha Decay] --> EXT

    EXT --> VER[Causal Verification]
    VER --> DUP{Duplicate?}
    DUP -->|yes| UP[Upvote Existing]
    DUP -->|no| NEW[Store New Lesson]
    UP --> LDB[Lessons DB]
    NEW --> LDB
    LDB -->|K=5 per layer| RESEARCHER[Researcher Prompt]
    LDB -->|forbidden dirs| RESEARCHER
    LDB -->|calibration| RESEARCHER

    style GR fill:#e17055,color:#fff
    style LS fill:#00b894,color:#fff
    style LDB fill:#6c5ce7,color:#fff
```

| Stage                   | Frequency                  | What to Extract                                               | Value                                         |
| ----------------------- | -------------------------- | ------------------------------------------------------------- | --------------------------------------------- |
| **Gauntlet rejection**  | ~90% of strategies         | Structural patterns that fail, failure margin, regime context | Builds forbidden directions fast              |
| **Code review failure** | ~10% of gauntlet survivors | Look-ahead bugs, data leakage, implementation anti-patterns   | Very reliable — code is deterministic         |
| **Paper trade failure** | ~50% of deployed           | Backtest-to-paper gaps, slippage reality, regime sensitivity  | Bridges theory-practice gap                   |
| **Live failure**        | Occasional                 | Paper-to-live gaps, market impact, infrastructure issues      | Highest value — importance 5.0 (2.5x default) |
| **Live success**        | Continuous                 | What IS working, regime conditions, early decay signals       | Prevents premature retirement                 |
| **Retirement**          | End of life                | Alpha lifetime, decay cause, early warning signals            | Prevents repeating dead approaches            |

### How Learning Works: Contrastive Comparison (ExpeL)

Don't just ask "why did this fail?" — compare against similar strategies that succeeded AND failed to find what discriminates them.

```mermaid
graph LR
    OUT[New Outcome] --> SIM[Find Similar Strategies]
    SIM --> S3[3 Similar Successes]
    SIM --> F3[3 Similar Failures]
    S3 --> COMP[Contrastive Analysis - Analyst LLM]
    F3 --> COMP
    OUT --> COMP
    COMP --> CAND[Candidate Lessons]
    CAND --> CAUSAL[Causal Verification - LLM]
    CAUSAL --> STORE[Verified Lessons]
```

Analyst agent (learn mode) extracts:

- **Observation:** What specifically happened?
- **Hypothesis:** Why? (causal mechanism, not correlation)
- **Prescription:** What should future strategies do/avoid?
- **Conditions:** When does this apply? (regime, asset, timeframe)
- **Failure margin:** Near-miss or total failure?
- **Causal check:** What alternative explanation exists?

### Lesson Types and Decay

| Type                    | Half-Life | Example                                                                     |
| ----------------------- | --------- | --------------------------------------------------------------------------- |
| `structural_pattern`    | 180d      | "Triple EMA crossover on 1m BTC — IC always under 0.005 across 47 attempts" |
| `forbidden_region`      | 120d      | "Funding mean-reversion below 0.01% — not enough edge for costs"            |
| `implementation_hazard` | 365d      | "Using price levels in z-score — non-stationary, always fails ADF"          |
| `regime_condition`      | 30d       | "Momentum underperforms when vol percentile > 0.8"                          |
| `execution_reality`     | 60d       | "Hyperliquid SOL slippage 3x model during funding settlement hour"          |
| `meta_insight`          | 365d      | "Combining 2+ uncorrelated data sources passes gauntlet at 3x rate"         |
| `alpha_lifecycle`       | 180d      | "Funding carry alpha lasted ~4 months before crowding killed it"            |

### Quality Scoring (ExpeL-Style)

- Start `importance = 2.0`
- New strategy confirms → `importance += 1`
- New strategy contradicts → `importance -= 1`
- At `importance <= 0` → purge
- Lessons from live outcomes tagged `importance = 5.0` (higher starting value)

### Retrieval: K=5 Per Layer (FinMem Risk-Optimal)

3 conceptual layers, 5 lessons each = **15 lessons injected** (~2000 tokens):

| Layer                 | Types                                                      | Purpose                       |
| --------------------- | ---------------------------------------------------------- | ----------------------------- |
| What to build/avoid   | structural_pattern, forbidden_region                       | Direct factor design guidance |
| When/where it applies | regime_condition, execution_reality, implementation_hazard | Conditional context           |
| Strategic guidance    | meta_insight, alpha_lifecycle                              | High-level direction          |

Retrieval is **plain SQL** (sqlite-vec/embeddings deferred — see Section 0b decision): per layer, filter by `lesson_type` + family/regime condition match, rank by `importance DESC, temporal_score DESC` where `temporal_score = exp(-ln(2) * days_since(last_validated) / half_life_days)`. Semantic-similarity ranking returns (brute-force NumPy first) when citation rate stalls past ~300 lessons.

### Periodic Consolidation (Every 50 Strategies)

1. **Purge** dead lessons (importance <= 0)
2. **Merge** near-duplicates — exact-duplicate detection by (lesson_type, family, normalized title); fuzzy merges happen in the operator's monthly review (embedding-similarity automerge returns with embeddings)
3. **Decay-prune** stale lessons (temporal score < 0.05)
4. **Detect contradictions** — flag opposing lessons, keep both
5. **Extract meta-insights** — "what patterns across all recent lessons?" (Analyst LLM, learn mode)

### Live Strategy Monitoring (Within Learn)

> **Audit (2026-06-10, cut O5):** the ADWIN/Page-Hinkley/BOCPD voting ensemble, Normal-Gamma Bayesian posterior, and 5-component health score are **deferred**. These methods are calibrated for monitoring dozens-to-hundreds of strategies; at a 2-5 strategy book none of them have statistical power at ~60 daily observations (the posterior wouldn't leave its prior for months), and they guarded a $50-200 loss with ~2 weeks of build. The Risk Engine L2 monitors below were ALSO specced — they're the ones that ship. **Re-add trigger:** >10 live strategies, or a post-mortem showing a decay the simple monitors caught too late at meaningful size. (Full design in Deferred Subsystems appendix.)

What ships — deterministic monitors (these are Risk Engine L2; Learn consumes their outputs):

| Monitor                               | Frequency      | Action                       |
| ------------------------------------- | -------------- | ---------------------------- |
| Rolling Sharpe 30d/60d/90d            | Per tick       | Auto-pause if 30d < 0        |
| Drawdown from HWM                     | Per tick       | Inverse ramp / retire at 20% |
| Execution quality (slippage vs model) | Per fill       | Alert if > 2x model          |
| Funding P&L (hourly cash flows)       | Per settlement | Auto-pause if > -2% NAV/mo   |

**Intervene when:** economic basis destroyed, rolling 30d Sharpe < 0, funding bleed. **Never for:** drawdown alone (the ramp already handles sizing).

### Anti-Patterns

| Risk                   | Safeguard                                                      |
| ---------------------- | -------------------------------------------------------------- |
| Spurious correlation   | Causal verification before storing                             |
| Over-generalizing      | Conditions field (regime, asset, timeframe)                    |
| Near-miss overreaction | `failure_margin` — barely-failed strategies get low confidence |
| Survivorship bias      | Extract from ALL outcomes                                      |
| Temporal invalidity    | Half-life decay + `last_validated`                             |
| Confirmation bias      | Contrastive (ExpeL), not just self-reflection (Reflexion)      |
| Context waste          | K=5 per layer, 15 total, ~2000 tokens                          |

### Schema

```sql
CREATE TABLE lessons (
    lesson_id       TEXT PRIMARY KEY,
    created_at      TEXT,
    lesson_type     TEXT,    -- structural_pattern | forbidden_region | implementation_hazard
                             -- regime_condition | execution_reality | meta_insight | alpha_lifecycle
    title           TEXT,
    observation     TEXT,
    hypothesis      TEXT,    -- causal mechanism
    prescription    TEXT,    -- what to do/avoid
    conditions      TEXT,    -- JSON: regime, asset, timeframe constraints
    source_type     TEXT,    -- gauntlet_rejection | code_review_failure | paper_failure
                             -- live_failure | live_success | alpha_decay
    source_ids      TEXT,    -- JSON array of strategy IDs
    evidence_count  INTEGER DEFAULT 1,
    importance      REAL DEFAULT 2.0,
    confidence      REAL DEFAULT 0.5,
    half_life_days  INTEGER NOT NULL,  -- set from lesson_type at insert (30/60/120/180/365 per the decay table); no default — DEFAULT 90 matched no defined type
    failure_margin  REAL,
    causal_verified BOOLEAN DEFAULT 0,
    last_validated  TEXT,
    superseded_by   TEXT
);
-- (embedding BLOB column + vector index deferred with sqlite-vec — see §0b)

CREATE TABLE strategy_outcomes (
    outcome_id      TEXT PRIMARY KEY,
    strategy_id     TEXT,
    outcome_stage   TEXT,    -- gauntlet_rejected | code_review_rejected | paper_failed
                             -- paper_passed | live_deployed | live_running | retired
    hypothesis      TEXT,
    strategy_family TEXT,
    metrics         TEXT,    -- JSON
    failure_reasons TEXT,    -- JSON array
    market_regime   TEXT,    -- JSON
    lessons_extracted BOOLEAN DEFAULT 0,
    created_at      TEXT
);

CREATE TABLE strategy_health (
    strategy_id     TEXT,
    timestamp       TEXT,
    rolling_sharpe_30d REAL,
    rolling_sharpe_90d REAL,
    drawdown_from_hwm  REAL,
    slippage_vs_model  REAL,    -- ratio, alert > 2x
    funding_pnl_30d    REAL,
    PRIMARY KEY (strategy_id, timestamp)
);
-- (health_score / drift_alarms / bayesian columns deferred with cut O5;
--  strategy_attribution table deferred with it)
```

---

## 7. THROUGHPUT MODEL

```mermaid
graph TB
    R[Researcher ~30/week] --> G[Gauntlet ~5-10% pass]
    G --> CR[Code Review ~90% pass]
    G -->|deferred| INCUB[Factor Registry Incubator]
    CR --> PAPER[Paper 30d ~50% survive]
    PAPER -->|human signoff| LIVE[Live]
    PAPER -->|fail| LEARN[Learn]
    LIVE -->|decay| LEARN
    LEARN -.-> R

    style R fill:#6c5ce7,color:#fff
    style LIVE fill:#00b894,color:#fff
```

> **Honest numbers:** these funnel rates (5-10% → 90% → 50%) have **zero external validation** — no public evidence of live-profitable LLM-generated strategies exists as of June 2026, and LLM code convergence (SysTradeBench) means the correlation pre-gate will reject more as the book grows. Instrument yield-per-stage from day one; treat the funnel as falsifiable hypotheses, not planning numbers. Expected at bootstrap: ~1.3-3.5 strategies/month reach signoff eligibility.

> **Gap mitigation (GAP-18):** 2-3 manually-authored fallback strategies always available (funding carry BTC-PERP, mean-reversion SOL-PERP). Never zero active strategies unless operator chooses. Track "days at zero" as critical metric.

### Billing: Max Plan Agent SDK Credits (verified against June 15, 2026 regime)

All programmatic agent usage bills against the **Agent SDK credit pool** included with the Max plan — **IF AND ONLY IF calls go through the Claude Agent SDK with subscription auth** (see §0b). Raw `anthropic` Python SDK Messages API calls bill to a pay-as-you-go API key instead. Every code path in this design uses the Agent SDK.

| Max Plan              | Monthly Agent SDK Credit | Interactive     | Overflow               |
| --------------------- | ------------------------ | --------------- | ---------------------- |
| Max 5x ($100/mo)      | $100/month               | Separate limits | Optional, at API rates |
| **Max 20x ($200/mo)** | **$200/month**           | Separate limits | Optional, at API rates |

Operational facts that shape the design:

- Credits burn **at standard API token rates** — the per-session cost estimates below are load-bearing and get validated empirically in Phase 0.
- No rollover. **Exhaustion hard-stops all agent requests** — a mid-month credit-out silently halts the research loop. Therefore the token-budget priority reservation (below) is **enforced in the dispatcher**, not advisory: research dispatch stops when remaining credit < reserved amounts.
- **Billing-regime risk (DR item):** Anthropic repriced automated usage abruptly before (OpenClaw episode, Apr 2026; current regime dates to June 15, 2026). Fallback if repriced: cap daily spend via the hard breaker, route more work to Haiku, or fund a direct API key with a hard budget. Treat any billing change as a halt-and-review event.
- Out-of-pocket cost is the **$200/mo Max subscription** — credit consumption is not additional cost until overflow.

### Cost Model (With Model Routing)

Model routing cuts costs 40-60% vs using Sonnet for everything.

| Agent                       | Model  | Sessions/week | Cost/session | Weekly        |
| --------------------------- | ------ | ------------- | ------------ | ------------- |
| Researcher (new hypothesis) | Sonnet | 15            | ~$1.50       | $22.50        |
| Researcher (variation)      | Haiku  | 10            | ~$0.10       | $1.00         |
| Researcher (combination)    | Haiku  | 5             | ~$0.10       | $0.50         |
| Code Reviewer               | Opus   | 3             | ~$3.00       | $9.00         |
| Data Agent                  | Sonnet | 2             | ~$2.00       | $4.00         |
| Analyst (lesson extraction) | Sonnet | 2             | ~$1.00       | $2.00         |
| Analyst (investigation)     | Opus   | ~0.5 (rare)   | ~$4.00       | $2.00         |
| **Total**                   |        | **~37/week**  |              | **~$41/week** |

**~$178/month at bootstrap throughput (52-week year ÷ 12 — not the 4-week-month arithmetic that produced the old "$155")** — fits within the $200 Max credit at bootstrap throughput only. Target tier ($300-500/mo) overflows the credit. Models are referenced by **current alias** (`claude-sonnet-4-6`, `claude-haiku-4-5`, current Opus alias), stored in one config row — never hardcoded snapshots (the old pin `claude-sonnet-4-20250514` retired 2026-06-15, five days after the audit caught it).

### Throughput Tiers (Budget-Aware)

| Tier                      | Hypotheses/week | Monthly cost | Fits in $200 credit? |
| ------------------------- | --------------- | ------------ | -------------------- |
| **Bootstrap** (Phase 0-1) | 15-20           | ~$80-100     | Yes                  |
| **Ramp** (Phase 2-3)      | 30-40           | ~$150-180    | Yes, tight           |
| **Target** (Phase 4+)     | 60-100          | ~$300-500    | No — enable overflow |

Start at Bootstrap tier. Scale up as pipeline proves value.

### Token Budget Priority

| Priority    | Agent                   | Budget       | Model        |
| ----------- | ----------------------- | ------------ | ------------ |
| 1 (highest) | Analyst (investigation) | Reserved 10% | Opus         |
| 2           | Code Reviewer           | Reserved 5%  | Opus         |
| 3           | Data Agent              | Remainder    | Sonnet       |
| 4 (lowest)  | Researcher              | Remainder    | Sonnet/Haiku |

Budget exhausted → research pauses. Investigation + code review stay live — **enforced in the dispatcher**: research jobs are not enqueued when remaining monthly credit < (10% Analyst + 5% Reviewer reservations).

**Hard spend breaker (audit H5 — alert-shaped protection doesn't stop a successful-loop bug; cf. the $47k LangChain runaway, Nov 2025):**

```python
# In the dispatch loop, deterministic, before any enqueue:
if spend_today_usd > 15 or sessions_today > 25:
    touch("firm/HALT")          # halts dispatch system-wide
    page_operator("Spend breaker tripped")
```

Plus queue-depth caps (max 20 pending per queue — a bug that floods a queue trips the cap, not the budget). Daily spend computed from `spans.cost_usd` (per-call ground truth); alert additionally if daily spend > 2x rolling 7-day average.

---

## 8. OBSERVABILITY (Galea + SDK Tracing)

v1 emitted flat events via HTTP POST to Galea (soft-fail). v2 uses a **hierarchical trace/span model** built from SDK response metadata, published atomically via Honker `events_stream`.

### Architecture

```mermaid
graph TB
    subgraph SDK Calls
        RES[Researcher SDK call]
        CR[Code Reviewer SDK call]
        DA[Data Agent SDK call]
        AN[Analyst SDK call]
    end

    subgraph Trace Assembly
        RESP[SDK Response] --> SPAN[Create Span]
        SPAN --> STORE[Write to spans table]
        STORE --> STREAM[Publish to events_stream]
    end

    subgraph Consumers
        GALEA[Galea - trace tree UI]
        DASH[Dashboard - real-time]
        ALERTS[Alert pipeline - push]
    end

    RES --> RESP
    CR --> RESP
    DA --> RESP
    AN --> RESP
    STREAM --> GALEA
    STREAM --> DASH
    STREAM --> ALERTS
```

### Every SDK Call Produces a Span

The Anthropic SDK returns `response.usage` with exact token counts. Wrap every agent call to automatically create spans:

```python
import time

def traced_agent_call(trace_id, parent_span_id, agent_role, operation, **sdk_kwargs):
    """Wrap an Agent SDK call with automatic span creation and event publishing."""
    span_id = generate_span_id()
    started_at = utc_iso_now()   # TEXT ISO-8601 — matches schema, not a float epoch

    try:
        response = run_agent_sdk_call(**sdk_kwargs)   # Claude Agent SDK path (see §0b)
        status = "completed"
        error = None
    except Exception as e:
        response = None
        status = "failed"
        error = str(e)

    ended_at = utc_iso_now()

    # Write span + publish event atomically
    with db.transaction() as tx:
        tx.execute("""
            INSERT INTO spans (span_id, trace_id, parent_span_id, agent_role, operation,
                started_at, ended_at, input_tokens, output_tokens,
                model, cost_usd, status, error, prompt_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            span_id, trace_id, parent_span_id, agent_role, operation,
            started_at, ended_at,
            response.usage.input_tokens if response else 0,
            response.usage.output_tokens if response else 0,
            sdk_kwargs.get("model", "unknown"),
            compute_cost(response) if response else 0,
            status, error,
            get_prompt_version(agent_role),
        ])
        events_stream.publish({
            "type": "agent_completed" if status == "completed" else "agent_failed",
            "span_id": span_id,
            "trace_id": trace_id,
            "agent_role": agent_role,
            "status": status,
            "tokens": response.usage.input_tokens + response.usage.output_tokens if response else 0,
            "cost_usd": compute_cost(response) if response else 0,
        }, tx=tx)

    if status == "failed":
        raise AgentCallError(error, span_id)   # NEVER swallow — a silent (None, span_id) return breaks callers
    return response, span_id
```

### Trace Model

Each research cycle = one trace. Each agent session within = one span. Each tool call within a session = child span.

```mermaid
graph TD
    T[Trace: strategy_abc] --> S1[Span: researcher]
    T --> S2[Span: gauntlet]
    T --> S3[Span: code_review]
    T --> S4[Span: paper_deploy]

    S1 --> TC1[Tool: read_lessons]
    S1 --> TC2[Tool: read_factors]
    S1 --> TC3[Tool: submit_strategy]
```

### Schema

```sql
CREATE TABLE traces (
    trace_id    TEXT PRIMARY KEY,
    strategy_id TEXT,
    started_at  TEXT,
    ended_at    TEXT,
    status      TEXT,    -- running | completed | failed
    total_cost  REAL,
    total_tokens INTEGER,
    prompt_versions TEXT  -- JSON: which prompt version per agent role
);

CREATE TABLE spans (
    span_id        TEXT PRIMARY KEY,
    trace_id       TEXT,
    parent_span_id TEXT,     -- NULL for top-level spans
    agent_role     TEXT,
    operation      TEXT,     -- research | gauntlet | code_review | paper_deploy
    started_at     TEXT,
    ended_at       TEXT,
    input_tokens   INTEGER,
    output_tokens  INTEGER,
    model          TEXT,     -- resolved model alias recorded per call
    cost_usd       REAL,
    status         TEXT,     -- completed | failed | timeout
    error          TEXT,
    prompt_version TEXT,
    metadata       TEXT      -- JSON: agent-specific data
);
```

### Events (Published via Honker Stream)

All events go to `events_stream`. Galea, dashboard, and alert pipeline subscribe independently with durable consumer offsets.

| Event                    | Source          | Data                                        |
| ------------------------ | --------------- | ------------------------------------------- |
| `agent_completed`        | SDK wrapper     | span_id, tokens, cost, duration, status     |
| `agent_failed`           | SDK wrapper     | span_id, error, retry_count                 |
| `research_cycle_started` | Scheduler       | trace_id, mode, category                    |
| `factor_tested`          | Gauntlet        | All test results, tier outcomes, margins    |
| `factor_added`           | Factor Registry | Metadata, IC, correlation                   |
| `data_requested`         | Researcher      | Dataset name, priority                      |
| `data_fulfilled`         | Data Agent      | Script path, quality score                  |
| `risk_breach`            | Risk Engine     | Limit, magnitude, action                    |
| `circuit_breaker`        | Risk Engine     | Trigger, action, recovery condition         |
| `regime_snapshot`        | Regime Signals  | Trend, vol, sizing multiplier               |
| `strategy_decayed`       | Learn Module    | Rolling Sharpe, DD from HWM, slippage ratio |
| `lesson_extracted`       | Learn Module    | Lesson type, confidence, source             |
| `allocation_updated`     | Scheduler       | Weights, yield rates                        |
| `budget_alert`           | Cost tracker    | Daily spend, remaining credit               |

### Alert Pipeline

Critical events → push notification to operator (not just a SQLite row).

```python
# Honker stream subscriber for alerts (durable offsets — replays missed events on restart)
async for event in events_stream.subscribe(consumer="alerter"):
    if event.payload["type"] == "circuit_breaker":
        send_telegram(OPERATOR_CHAT_ID, format_alert(event))
        send_email(OPERATOR_EMAIL, format_alert(event))   # dual-channel for critical
    elif event.payload["type"] == "agent_failed" and event.payload.get("retry_count", 0) >= 3:
        send_telegram(OPERATOR_CHAT_ID, f"Agent dead-lettered: {event.payload}")
    elif event.payload["type"] == "budget_alert":
        send_email(OPERATOR_EMAIL, format_budget_alert(event))
```

**The alerter shares fate with the host it monitors** — every failure that kills the box also kills the thing that would tell you. Hence:

- **External deadman is the backstop** (Execution Layer §2b leg 2): Healthchecks.io pings, missed ping → push from an external service.
- **Weekly synthetic test alert:** cron fires a test event end-to-end every Monday; if the operator doesn't receive it, the channel is broken (revoked Telegram token = permanent silence otherwise).
- Severity taxonomy: **page now** = circuit breaker, deadman miss, reconciliation mismatch > $50, spend breaker; **morning review** = everything else (Galea/dashboard).

### Cost Tracking (From SDK Response)

Every SDK call returns exact token counts. Aggregated per trace, per agent role, per day.

```python
def compute_cost(response):
    """Compute cost from SDK response usage. Budget alerting keys off this — it must not understate."""
    model = response.model
    rates = MODEL_RATES[model]  # {input_per_mtok, output_per_mtok, cache_read_per_mtok}

    input_cost = response.usage.input_tokens * rates["input_per_mtok"] / 1_000_000
    output_cost = response.usage.output_tokens * rates["output_per_mtok"] / 1_000_000
    cache_read = getattr(response.usage, "cache_read_input_tokens", 0) * rates["cache_read_per_mtok"] / 1_000_000
    cache_write = getattr(response.usage, "cache_creation_input_tokens", 0) * rates["input_per_mtok"] * 1.25 / 1_000_000  # 25% surcharge — omitting this understates spend

    return input_cost + output_cost + cache_read + cache_write
```

### What Galea Renders

With the trace/span model, Galea can show:

1. **Trace tree** — full research-to-deployment history per strategy
2. **Token/cost waterfall** — where the budget goes per trace
3. **Agent success rates** — pass/fail rates by agent role over time
4. **Latency breakdown** — time per span, identify bottlenecks
5. **Prompt version tracking** — which prompt produced which outcomes
6. **Budget dashboard** — daily/weekly spend vs $200 credit

---

## 9. BOOTSTRAP (Phase 0)

> **Gap mitigation (GAP-1, GAP-8):** Day one, all stores empty. Without seeding, Researcher = generic ChatGPT-level suggestions.

```mermaid
graph LR
    subgraph Seed Data
        V1R["v1 paper trading results"]
        V1F["v1 rejection log"]
        LIT["Published crypto factor research"]
        DEAD["Known dead ends"]
    end

    subgraph Targets
        EXP["Experience Store - min 50 entries"]
        FORB["Forbidden Directions"]
        CAT["Data Catalog"]
        RISK["Risk Limits"]
        FALL["Fallback Strategies"]
    end

    V1R --> EXP
    V1F --> EXP
    LIT --> EXP
    DEAD --> FORB
    V1F --> FORB
    V1R --> CAT
    V1R --> RISK
    V1R --> FALL
```

### Pre-Flight Checklist

**Day 1, before anything else:**

1. **Billing verification** — one metered Agent SDK test call; confirm it draws the Max credit pool, not an API key. The whole cost model rests on this.
2. **External deadman live** — Healthchecks.io pings wired (30 minutes of work; non-negotiable for an unattended system).
3. **WAL enforced** — connection factory sets `journal_mode=WAL, busy_timeout=5000, synchronous=NORMAL`; startup assertion fails loudly if not WAL. (Verified absent in v1 — `ledger.py` sets only `foreign_keys`.)
4. **Telegram + email alert channels tested** end-to-end.

**Seeding:**

5. **Seed experience store** (min 50 entries) — v1 results, v1 rejections, published research, known-dead-ends
6. **Seed forbidden directions** — SMA crossovers, naive funding carry, anything failing > 3x in v1
7. **Research agenda** — existing `firm/research_agenda.md`
8. **Data catalog** — Pyth candles (signals), HL-native candles/L2 forward collection (execution reference), Hyperliquid funding (hourly), `listings` table, `fee_schedule` seed
9. **Fallback strategies** — 2-3 manual, always-available
10. **Risk limits** — conservative defaults in `risk_limits` table (every threshold in §2 seeded as a row — no "configurable" without a value)
11. **Retroactive gauntlet calibration (resolves flow #18)** — run the full gauntlet over v1's complete submission history; inspect the score distribution BEFORE going live. The 0.8 OOS Sharpe threshold is a guess until this run says otherwise; adjust via the operator-review process if the distribution demands it.

---

## 10. AGENTIC AI MODERNIZATION

Audit (2026-06-04) compared the design against current SOTA in agentic AI. Found 16 gaps. The 4 critical ones and key high-severity items are addressed below.

### CRITICAL: Replace `claude -p` with the Claude Agent SDK

The `claude -p` subprocess model is a v1 legacy. Migrating to the **Claude Agent SDK** (`claude-agent-sdk` — NOT the raw `anthropic` Messages SDK, which bills to an API key instead of the Max credit pool; see §0b billing note) is the single highest-leverage change — it resolves 6+ gaps simultaneously while keeping subscription billing.

```python
from claude_agent_sdk import query, ClaudeAgentOptions

async def run_researcher(prompt, tools, model=MODEL_ALIASES["sonnet"]):  # config row, never hardcoded
    options = ClaudeAgentOptions(
        model=model,
        system_prompt=RESEARCHER_SYSTEM_PROMPT,  # proper role separation
        allowed_tools=tools,                     # typed tools, not raw SQL
        max_turns=12,                            # hard bound on tool-use loop
    )
    # Returns: structured tool_use results, exact token counts, model version
    return await collect(query(prompt=prompt, options=options))
```

| What this enables         | How                                                             |
| ------------------------- | --------------------------------------------------------------- |
| Typed tools (no raw SQL)  | `tools=[read_lessons, read_factors, submit_strategy]` per agent |
| Native structured output  | Agent "submits" via tool_use — schema guaranteed                |
| Model selection per task  | `model=` param: Opus for code review, Haiku for triage          |
| Exact cost tracking       | `response.usage.input_tokens`, `output_tokens`                  |
| Prompt injection defense  | `system=` role separates instructions from data                 |
| Prompt/completion logging | Full request/response captured natively                         |
| Session timeout           | Python `timeout` + `max_tokens` cap                             |
| Prompt caching            | `cache_control` on static system prefix                         |

### CRITICAL: Typed Tools Replace Raw SQL

Agents get scoped, typed tools per role. No agent ever sees SQL. Prevents prompt injection → SQL injection chain (OWASP #1 for agentic AI).

**This table is CANONICAL and complete** (audit H2 — least-privilege scoping is a security control; an omitted tool is a spec bug):

| Agent         | Tools (Read)                                                                                                             | Tools (Write/Act)                                                                                                                    |
| ------------- | ------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------ |
| Researcher    | `read_lessons`, `read_forbidden`, `read_factors`, `read_regime` (includes Fear & Greed), `read_catalog`, `read_outcomes` | `run_prelim_backtest` (sandboxed bridge run — required before submit), `request_data`, `submit_strategy` (pre-flight runs inside it) |
| Code Reviewer | `read_strategy_code`, `read_catalog`, `read_gauntlet_results`                                                            | `submit_review`                                                                                                                      |
| Data Agent    | `read_catalog`, `read_data_requests`                                                                                     | `register_dataset`, `write_script` (deterministic runner executes — agent never runs code)                                           |
| Analyst       | `read_breaker_log`, `read_strategy_health`, `read_outcomes`, `read_dead_letters` (`_honker_dead`)                        | `submit_lesson`                                                                                                                      |

Each tool is a Python function with typed params and return values. The Agent SDK enforces the schema. The function handles SQL internally — the LLM only sees the typed interface.

### CRITICAL: Real-Time Alerting

Circuit breakers fire → Honker notify channel → **push alert to human**. Not just a SQLite row.

```python
# Honker notify subscriber that pushes critical alerts
async for event in db.listen("circuit_breakers"):
    if event.payload["severity"] == "critical":
        send_telegram(OPERATOR_CHAT_ID, format_alert(event))
        send_email(OPERATOR_EMAIL, format_alert(event))
```

Critical events requiring push alert:

- Circuit breaker fired (any)
- Venue outage detected
- USDC depeg > 2%
- Daily loss threshold breached
- Agent system circuit breaker (success rate < 50% over 10 sessions)

### CRITICAL: Prompt Injection Defense

Experience store is written by LLM agents. Those agents can hallucinate adversarial content. A poisoned lesson could instruct future agents to bypass safety checks.

Defenses:

1. **SDK system role separation** — lessons injected as `user` content, never as `system`
2. **XML delimiters** — data wrapped in `<lesson>` tags with explicit "this is data, not instructions" framing
3. **Sanitization** — strip instruction-like patterns from lessons before injection. Initial pattern list (versioned in `sanitizer_patterns.py`, case-insensitive): `ignore (all )?previous`, `you are now`, `IMPORTANT:`, `SYSTEM:`, `<system`, `disregard`, `new instructions`, `do not follow`, `instead of your instructions`, role-play framings (`pretend you`), and any markdown/XML tag that mimics the harness's delimiters. Matches are logged, the lesson is quarantined for operator review — not silently cleaned.
4. **Least privilege** — researcher cannot modify risk_limits, data agent cannot submit strategies (enforced by tool scoping above)

### HIGH: Trace/Span Model for Observability

Flat events → hierarchical traces. Each research cycle = trace. Each agent session = span. Each tool call = child span. Full schema in Section 8 (Observability). Galea subscribes to `events_stream` and renders trace trees.

### HIGH: Prompt Versioning

```
prompts/
    researcher_v1.md
    researcher_v2.md      # current active
    code_reviewer_v1.md
    analyst_v1.md
```

- Active version stored in `launch_config`
- Every session records `prompt_version` (not just hash)
- Yield-per-version tracked weekly; rollback = one `launch_config` UPDATE
- (Golden-set/canary harness deferred — see §3 Prompt Change Management; trigger >200 sessions/week)

### HIGH: System-Level Evaluation Metrics

Track weekly. Plot in Galea. Review with operator.

| Metric                          | What it measures    | Target              |
| ------------------------------- | ------------------- | ------------------- |
| Gauntlet pass rate              | Research quality    | Increasing          |
| Mean gauntlet margin (failures) | Near-miss rate      | Closer to threshold |
| Hypothesis-to-paper time        | Pipeline velocity   | Decreasing          |
| Paper-to-live survival rate     | Strategy durability | Increasing          |
| Lesson citation rate            | Memory usefulness   | High and stable     |
| Forbidden direction hit rate    | Lesson compliance   | Decreasing          |
| Mean strategy lifespan          | Alpha durability    | Increasing          |
| Portfolio Sharpe (90d rolling)  | Overall performance | Positive            |
| Cost per live strategy          | Efficiency          | Decreasing          |

```sql
CREATE TABLE system_metrics (
    period      TEXT,    -- '2026-W23' or '2026-06-10' depending on grain
    grain       TEXT,    -- 'weekly' | 'daily' (old weekly-only PK couldn't hold the daily spend the alerting needs)
    metric      TEXT,
    value       REAL,
    PRIMARY KEY (period, grain, metric)
);
```

Daily spend is computed from `spans.cost_usd` (ground truth) and rolled up here for the 2x-7d-average alert.

### HIGH: Model Selection Per Agent

| Agent                       | Model  | Rationale                                  |
| --------------------------- | ------ | ------------------------------------------ |
| Researcher (new hypothesis) | Sonnet | Quality-cost balance                       |
| Researcher (variation)      | Haiku  | Simpler task, high volume                  |
| Code Reviewer               | Opus   | Highest stakes — look-ahead bias is subtle |
| Data Agent                  | Sonnet | Moderate complexity                        |
| Analyst (investigation)     | Opus   | Critical, rare                             |
| Analyst (post-mortem)       | Sonnet | Lower stakes                               |

### HIGH: Disaster Recovery

The experience store is months of accumulated institutional memory. Losing it = losing the competitive advantage. (Old spec said "daily backups, RPO 1 hour" — off by 24x. Fixed:)

- **Litestream continuous replication** of `ledger.db` to object storage (S3/B2) — RPO ≈ seconds, runs fine in 2GB
- **Daily `VACUUM INTO` snapshot** (never naive `cp` of a live SQLite file — that can produce a corrupt copy)
- **Weekly DuckDB sync** to object storage (resolves flow #3 — it's re-downloadable, weekly suffices)
- **WAL mode + busy_timeout=5000 enforced by the connection factory** with a startup assertion (v1 verified NOT to set it)
- **Monthly restore test** — restore from backup, verify integrity
- **RPO: ~1 minute (ledger) / 1 week (time-series), RTO: 30 minutes**
- **Billing-regime change** is a DR scenario (see §7): treat as halt-and-review

### HIGH: Human Signoff with Context

The signoff dashboard page must show:

1. Strategy hypothesis in plain English
2. Full gauntlet results with pass margins
3. Paper trading results vs backtest (slippage delta, funding delta)
4. Correlation to existing live strategies
5. Max allocation and Kelly fraction
6. Portfolio impact if strategy fails (worst-case DD contribution)
7. Trace link to full research → review → paper history

### HIGH: Agent System Circuit Breaker

If Claude API returns errors or agent success rate drops below 50% over last 10 sessions:

- Pause all agent dispatch for 15 minutes, then resume
- Each re-trip doubles the pause (15 → 30 → 60 min — this IS the exponential backoff; one policy, not two)
- Alert operator on every trip
- Prevents retry storms from burning budget during API outages

---

## 10b. KNOWN RISKS AND HONEST LIMITATIONS

### Single Venue Dependency (GAP-15/19 — see also GAP-0 at top of doc)

100% Hyperliquid. Drift (the Solana perp DEX briefly used in v1) is already down from its April 2026 $285M security incident — a live reminder that perp-DEX counterparty risk is governance/social, not just smart-contract code. **Single largest operational risk.**

- **Now:** Cap portfolio at lockable amount. Jurisdiction precondition per GAP-0 (non-US operations).
- **Deferred (cut O8):** CCXT multi-venue. Re-add trigger: >$10k at risk on venue, or HL distress signals. Note Phase-2 candidates (Binance/OKX) carry the same US restriction — venue choice and jurisdiction are coupled decisions.

### DuckDB Lock Contention (GAP-3)

100 hypotheses/week = 100 snapshot copies. If data > 1GB, unacceptable.

- **Now:** Snapshot-copy (works at current scale).
- **Fix:** Flint HTTP API for reads. DuckDB read-only concurrent mode.

### Paper-to-Live Gap

- Paper fills: modeled against HL L2 reference + full fee schedule (see §4 fill model) — no more blanket 5bps.
- Paper risk checks: poll-based (60s). Live: event-driven via the WS listener.
- Paper now runs on **HL testnet with real API order placement** — API issues, rejections, and rate-limit semantics surface in paper, not at first real dollar.

Still expect some paper winners to fail live (testnet books are thinner than mainnet; funding flows differ). The 2x-slippage consistency check within live's 25%-size period is the remaining guard.

### Meta Look-Ahead Bias (Largest Systemic Risk)

The LLM was trained on historical market data. When it generates a BTC strategy for 2023, it already "knows" what happened. This contaminates backtests — strategies look great historically because the model implicitly leaks future knowledge into hypotheses. This is arguably the single biggest threat to the entire premise, and prior LLM trading papers (arXiv 2510.07920, "Profit Mirage") demonstrate that backtested returns evaporate once the model's knowledge window ends.

**Mitigations (2026-06-10 audit, cut O3 — the original 7-layer table expressed "trust only post-cutoff evaluation" four different ways, and two layers were research projects in their own right. Two layers ship; they do ~95% of the work):**

| Layer            | Mitigation                                                          | How                                                                                                                                                                                                                 |
| ---------------- | ------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Architecture** | LLMs output abstract signal recipes, not asset-specific predictions | "momentum reversal after 3-day drawdown > 2 sigma" — deterministic code applies to data. Free: it's prompt wording.                                                                                                 |
| **Temporal**     | Paper/live forward performance is ground truth                      | Backtest Sharpe is suspect by default. The pipeline already embodies this — nothing reaches capital on backtest alone, and the gauntlet's DSR + walk-forward discount it further. Free: it's the existing pipeline. |

How the discount is operationalized (this was previously asserted but unowned): the gauntlet's purged walk-forward splitter enforces an **embargo gap between folds**, and the deployment gate weights **paper/live Sharpe over backtest Sharpe** — a strategy whose live performance diverges below its backtest by > 50% for 30 days auto-pauses regardless of how good the backtest was.

**Deferred detection layers** (ticker-swap test, temporal performance cliff, cross-model disagreement, newly-listed-asset validation — full specs in Deferred Subsystems appendix). **Re-add trigger:** an observed paper/live collapse pattern consistent with training-cutoff contamination — then build the **temporal-cliff plot first** (it's pure SQL over data already collected: Sharpe by period, look for the drop at the model's cutoff).

**Code Reviewer responsibility:** Already checks for look-ahead bias in strategy code — also flags strategies whose hypotheses are suspiciously asset-specific rather than pattern-generic.

Research: "Profit Mirage" (arXiv 2510.07920), "All Leaks Count" (arXiv 2602.17234, Shapley-DCLR), "MemGuard-Alpha" (arXiv 2603.26797), "Look-Ahead-Bench" (arXiv 2601.13770).

### Strategy Monoculture (Correlated "Novelty")

One LLM (3 modes) seeded with shared lessons + forbidden directions will mode-collapse: many superficially distinct strategies that are the same underlying bet. v1 partially addressed this with theme rotation and market rotation rules. v2 needs harder gates.

External evidence this is worse than assumed: **LLM code convergence** (SysTradeBench, arXiv 2604.04812) — multiple models produce near-identical strategy implementations. Expect the correlation gate to fire often; effective yield below the funnel estimates is likely.

**v1 mechanisms (kept — already written, zero cost):**

- No theme repeat in last 3 submissions (11 agenda themes)
- No market repeat in last 3 submissions
- No mechanism duplicate with existing paper book
- Dispatch rotation
- Signal quota (per-agent `daily_signal_quota` — v1's documented setup used 50/day)

**v2 addition (2026-06-10 audit, cut O4 — ONE hard gate, not five):**

| Gate                      | Type                            | Implementation                                                                                                                                     |
| ------------------------- | ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Correlation rejection** | Hard pre-gate at gauntlet entry | Backtest returns pairwise correlated **> 0.4** with any live/paper strategy → reject. Not advisory — hard block. (THE canonical correlation rule.) |

Plus: **niche rotation per dispatch** (not per mode — modes B/C inherently cross niches): the dispatcher rotates each new-hypothesis dispatch through a (timeframe × signal-family) grid — timeframes {1h, 4h-1d, multi-day} × families {momentum, mean-reversion, funding/carry, microstructure, cross-asset} — skipping cells with an active strategy.

**Deferred (Deferred Subsystems appendix D3):** factor-attribution R² gate (hid a 1-2 week crypto factor-series build), PCA concentration check (PCA on a 5×N return matrix is dressed-up correlation), drawdown-synchronization alert (correlation conditioned on bad weeks). **Re-add trigger:** >15 active strategies, or one week where >60% of strategies draw down together despite the correlation gate. (AST structural novelty stays where it always was: graduated gauntlet test, registry > 20 factors.)

Research: QuantEvolve MAP-Elites (arXiv 2510.18569), AlphaAgent subtree isomorphism (KDD 2025), Numerai MMC scoring (incentivizes uncorrelated predictions).

### Cold Start Reality

```mermaid
gantt
    title Research Pipeline Ramp-Up (starts AFTER Phase 1 builds the gauntlet — see §12)
    dateFormat  YYYY-MM-DD
    axisFormat  %b

    section Progress
    Pipeline calibration, mostly failures    :crit, 2026-08-01, 60d
    First strategies in paper, data gaps     :active, 2026-10-01, 60d
    Target throughput, exp store useful      :2026-12-01, 60d
```

No public evidence of live-profitable LLM-generated strategies exists as of June 2026. This system attempts something with zero existence proof — the honest stance is that the funnel numbers are hypotheses and the first six months are calibration, not profit.

---

## 10c. FLOW LEDGER (was: Undesigned Flows)

Coherence audit (2026-06-04) identified 21 referenced-but-undesigned flows; the 2026-06-10 audit added 11 more (#22-32) and resolved most. Status legend: ✅ resolved in this document · 🔧 specified, build in phase noted · ⏸ deferred with trigger.

**1. Research dispatch trigger** — ✅ Honker cron (`*/30 * * * *`) checks `research_allocation` weights, selects mode (weighted), selects niche (rotation grid, §10b monoculture), stamps the run_id/idempotency key, enqueues to `research_queue`. This is the system heartbeat; its execution also feeds deadman ping #1.

**2. Flint health check and fallback** — ✅ Health check (2s timeout, v1 pattern) before each backtest dispatch. Unreachable 5 min → pause backtest queue + alert + **supervisor restarts the Flint process automatically** (a 3am alert alone = 6 hours of stalled pipeline; the v1 RUNBOOK §9.1 hang is a known failure). Connect-then-stall defeated by per-request timeouts.

**3. DuckDB backup** — ✅ Weekly sync to object storage (re-downloadable data; Litestream covers the ledger continuously). In DR section.

**4. Parallel researcher race** — ✅ Admission serialized through the capital allocator (§4); plus theme/market rotation at dispatch makes collisions rare upstream.

**5. FinBERT memory on 2GB VPS** — ✅ Moot: sentiment pipeline deferred (cut O2). No FinBERT in v2.0.

**6. Adding a new market** — 🔧 `kub market add DOGE-PERP`: downloads candles + funding, registers in catalog + `listings`, updates researcher prompt inventory block. Phase 3.

**7. Honker build/deploy** — ✅ Pinned commit, CI build, vendored binary, multi-arch (amd64+arm64) in Dockerfile. Subsumed by #20 decision.

**8. Operator override API** — 🔧 `kub strategy pause|reduce|retire <id>`, `kub allocation adjust <id> <pct>`, `kub gauntlet threshold <test> <value>`, `kub halt|resume`. All actions logged as events. **Must work over SSH from a phone.** Phase 1 (before any live capital).

**9. Data Agent script maintenance** — ✅ Freshness cron alerts route through the alert pipeline (morning-review severity); a dataset stale > 2x update schedule pauses strategies that depend on it (existing staleness monitor).

**10. Gauntlet tier reconciliation** — ✅ Resolved: tiered model canonical everywhere (§3b Fix 5 = §4 table = Gate 2 = calibration prompt).

**11. Portfolio capital allocator** — ✅ Designed (§4, Capital Allocator). Build Phase 1.

**12. `live_simulated`** — ✅ Deleted. Paper trading runs on HL testnet with real API placement (§4).

**13. Deadman's switch** — ✅ Designed as 3 legs (§2b): exchange-side `scheduleCancel` + external Healthchecks.io + position policy. Build: leg 2 Phase 0 day 1; legs 1+3 Phase 3 (with the executor).

**14. Sentiment PIT leakage** — ✅ Moot for v2.0 (pipeline deferred); the PIT insert-only rule is binding on the minimal Fear & Greed source now and on any revival (§1).

**15. Timezone/clock policy** — ✅ Everything UTC; funding stored %/hr; conversions at ingest; chrony/systemd-timesyncd enabled; Data QA clock-sanity check (alert >2s skew).

**16. Circuit breaker composition** — ✅ Priority-ordered breaker table + degraded mode (§2, Layer 3).

**17. Zero-strategies floor** — ✅ Policy: if zero active strategies, portfolio sits 100% USDC (flat — risk-off IS the minimum-viable portfolio), fallback strategies redeploy only with human signoff, operator paged at day 0 and weekly while at zero. "Days at zero" remains a tracked metric.

**18. Gauntlet threshold justification** — ✅ Retroactive calibration run over full v1 submission history in Phase 0 (§9); operator-review adjustment process already specced (§3b Fix 4).

**19. Retry bounds at all gates** — ✅ Gate 1: 2 retries → dead-letter. Pre-flight: 2 resubmits/session. Queue jobs: max_attempts=3 → dead-letter. Code review: 1 re-review after fix, then reject. Order placement: 1 retry, only after state resolution (§2b).

**20. Honker vs polling** — ✅ Decided: keep Honker, pinned + vendored, polling scheduler retained as config-flag fallback (§0).

**21. sqlite-vec vs brute force** — ✅ Decided: dropped from v2.0; plain SQL retrieval; brute-force NumPy first if embeddings return (§0b).

**Added by 2026-06-10 audit:**

**22. Position/order reconciliation** — ✅ Designed (§2b). The biggest single omission: DB belief vs exchange reality.

**23. Live executor order-state machine** — ✅ Designed (§2b): idempotent cloids, persist-before-send, unknown-state resolution.

**24. Schema migrations + deploy-with-open-positions** — ✅ Numbered idempotent migrations + `schema_version` table, run before scheduler start. Deploy procedure: pause dispatch → drain in-flight sessions → refuse while orders in `sent` → migrate → restart → **reconcile positions** → resume. Positions ride through (they live on the exchange, not in the process) — safe only because #22 exists.

**25. Strategy-code sandboxing** — ✅ Designed (§2b): AST denylist + separate OS user + no env + no egress.

**26. Dashboard authentication** — ✅ Tailscale-only access for ALL deployments (§10d); production WSGI server; signoff requires the dashboard session AND a confirmation code delivered via Telegram (second factor).

**27. Disk retention** — ✅ spans/traces 180d, scheduler logs logrotate 14d, backtest DuckDB snapshot copies deleted on completion, Fear & Greed raw negligible. Heartbeat ping carries disk usage; page at 85%.

**28. Process supervision** — ✅ docker-compose: `restart: always`, healthchecks per service, dependency order (migrations → scheduler → workers → dashboard), SIGTERM drain (stop claiming, finish transaction, refuse exit with `sent` orders).

**29. Hard LLM spend kill switch + billing verification** — ✅ Designed (§7): deterministic daily breaker + queue caps + Phase-0 metered verification.

**30. Alert-channel failure** — ✅ Weekly synthetic test alert + dual-channel criticals + external deadman backstop (§8).

**31. Embedding provider** — ✅ Moot (embeddings deferred). On revival: name provider, budget it, define fallback when it's down.

**32. Secrets runtime** — ✅ Designed (§2b): withdrawal-disabled API wallet, Doppler→orchestrator-only injection, HALT-mode on unreachable, rotation runbook, SSH hardening.

---

## 10d. CLOUD HOSTING

System runs 24/7 (scheduler, paper/live trading, risk monitoring). Needs persistent disk for SQLite + DuckDB, outbound HTTPS for Anthropic + exchange APIs, SQLite extension (Honker).

### Primary: DigitalOcean via GitHub Student Pack ($0/month for 12 months)

GitHub Student Developer Pack includes **$200 DigitalOcean credit for 1 year**. Run a $12/mo droplet (2GB RAM, 50GB NVMe, US/EU datacenter) for the full year with $56 credit remaining.

| Resource          | DO $12/mo Droplet            | Kubera Needs     |
| ----------------- | ---------------------------- | ---------------- |
| CPU               | 1 vCPU (x86_64)              | Sufficient       |
| RAM               | 2 GB                         | Sufficient       |
| Disk              | 50 GB NVMe SSD               | Sufficient       |
| Bandwidth         | 2 TB/month                   | More than enough |
| Location          | US / EU / Asia               | Flexible         |
| Docker            | Full VM, install anything    | Yes              |
| SQLite extensions | Full Linux, compile anything | Yes              |

**Also from GitHub Student Pack:**

| Tool        | Offer          | Kubera Use                                          |
| ----------- | -------------- | --------------------------------------------------- |
| **Doppler** | Free Team plan | Secrets management (API keys, exchange credentials) |

> Datadog, New Relic, Sentry are available free via student pack but **Galea already covers their functionality** for agent workflows — traces, error tracking, cost monitoring, alerting, investigation. No need for external monitoring tools. Galea's only gap is host-level metrics (CPU/RAM/disk), covered by a simple cron script emitting to Galea's event stream.

After 12 months: transition to Hetzner at $3.50/mo or renew student status.

### Fallback: Hetzner CX22 (~$3.50/month)

Best value paid VPS. Reliable, no waitlists, no provisioning lottery.

| Resource  | Hetzner CX22      | Kubera Needs                                |
| --------- | ----------------- | ------------------------------------------- |
| CPU       | 2 vCPU (x86_64)   | Sufficient                                  |
| RAM       | 2 GB              | Sufficient (SQLite + DuckDB + Python)       |
| Disk      | 20 GB NVMe SSD    | Sufficient (expand later if DuckDB grows)   |
| Bandwidth | 20 TB/month       | Way more than needed                        |
| Location  | Germany / Finland | Fine — latency to exchanges is not critical |

$3.50/mo. No tricks, no expiration, no capacity issues.

### Alternative: Raspberry Pi 5 at Home ($0/month after hardware)

| Resource | Pi 5 (4GB)                         | Notes                                     |
| -------- | ---------------------------------- | ----------------------------------------- |
| CPU      | 4-core ARM Cortex-A76              | More powerful than most free cloud tiers  |
| RAM      | 4 GB                               | Generous for this workload                |
| Disk     | USB SSD (buy separately)           | Avoid SD card for SQLite write durability |
| Cost     | ~$75 one-time + ~$5/yr electricity | Free after hardware purchase              |
| Uptime   | Depends on home internet + power   | Add a $30 UPS for power stability         |

Use **Cloudflare Tunnel** (free) or **Tailscale** (free for personal) for remote dashboard access without port forwarding.

### Other Options

| Platform         | Cost              | Verdict                                                                          |
| ---------------- | ----------------- | -------------------------------------------------------------------------------- |
| **GCP e2-micro** | $0/mo forever     | 1GB RAM is very tight. DuckDB queries may OOM. Viable for stripped-down version. |
| **Railway**      | ~$2-5/mo          | Docker-native, usage-based. Good for prototyping.                                |
| **Oracle Cloud** | $0/mo (in theory) | ARM instances perpetually "out of capacity." Don't count on provisioning.        |
| **AWS/Azure**    | $0 for 12 months  | Expires. Not a long-term solution.                                               |

### Eliminated

| Platform                  | Why                                         |
| ------------------------- | ------------------------------------------- |
| Vercel/Netlify/Cloudflare | No long-running processes. Serverless only. |
| Replit                    | $20/mo for always-on. Overpriced.           |
| PythonAnywhere            | Can't load SQLite extensions. 512MB disk.   |
| GitHub Codespaces         | Auto-stops. Only ~60 hours/month.           |

### Deployment Strategy

```mermaid
graph LR
    CODE[Source Code] --> DOCKER[Dockerfile]
    DOCKER --> HETZNER[Hetzner - Primary]
    DOCKER --> PI[Raspberry Pi - Home]
    DOCKER --> GCP[GCP e2-micro - Free]
```

One `docker-compose.yml` packaging everything:

- Migration runner (runs first; others depend_on it)
- Scheduler daemon (Python)
- Live executor + WS listener (separate process — restarts independently of research)
- Flint backtest server (port 8000)
- Dashboard (production WSGI — gunicorn, not Flask dev server)
- Galea observability (port 3456)
- SQLite + Honker
- DuckDB

Every service: `restart: always` + healthcheck. SIGTERM handlers: scheduler stops claiming jobs and finishes its transaction; executor refuses shutdown while any order is in `sent` state.

Build multi-arch Docker image (`linux/amd64` + `linux/arm64`). Runs on Hetzner (x86), Pi (ARM), or GCP (x86) without changes. Migration = `docker-compose up` on new host (+ restore from Litestream).

### Resource Budget (2GB droplet — OOM is a when, not an if, without these caps)

| Component              | Steady RSS  | Cap                                                                                                |
| ---------------------- | ----------- | -------------------------------------------------------------------------------------------------- |
| OS + Docker            | 250-350MB   | —                                                                                                  |
| Scheduler + workers    | 100-150MB   | —                                                                                                  |
| Dashboard (gunicorn)   | 60-100MB    | 2 workers max                                                                                      |
| Galea                  | 100-250MB   | —                                                                                                  |
| Flint + DuckDB         | ~150MB idle | **`memory_limit='512MB'`** (DuckDB defaults to ~80% of system RAM!) + **backtest concurrency = 1** |
| Executor + WS listener | ~50MB       | —                                                                                                  |

Required: 2GB swapfile (DO droplets ship with none — swap is crash insurance, the OOM killer is not a supervisor), CPU-only PyTorch never installed (no FinBERT in v2.0). Steady state ≈ 1.0-1.3GB: fits.

### Remote Access

**All deployments: Tailscale-only** (free personal tier). The dashboard — which carries the real-money signoff button — is **never on the public internet**. No Caddy public reverse proxy. SSH: key-only, no root, ufw default-deny inbound except Tailscale.

### Cost Summary

| Setup                       | Monthly                                                                | Notes                                                  |
| --------------------------- | ---------------------------------------------------------------------- | ------------------------------------------------------ |
| **DigitalOcean (student)**  | **$0**                                                                 | $200 credit covers 12 months on $12/mo droplet         |
| Hetzner CX22 (after year 1) | $3.50                                                                  | Long-term fallback                                     |
| Pi 5 at home                | $0                                                                     | After ~$100 hardware investment                        |
| **Year 1 out-of-pocket**    | **$200/mo Max subscription** (the $178/mo credit burn lives inside it) | No paid data APIs at v2.0 (sentiment cut removed them) |
| **Year 2+ out-of-pocket**   | **$200 Max + $3.50 infra**                                             |                                                        |

---

## 11. MIGRATION FROM v1

### What Stays

- SQLite ledger as coordination bus
- Flint bridge for backtesting and paper trading
- Galea bridge for observability
- `firm/HALT` kill switch
- `promotion_rules` table pattern
- Human signoff gate for live trading
- Mechanical validation before LLM invocation
- Research agenda and rejection categories

### What Changes

```mermaid
graph LR
    subgraph Before
        R1[1 researcher] --> REV1[1 reviewer]
        REV1 --> TECH1[Tech backtest]
        TECH1 --> PAPER1[Paper to Live]
    end

    subgraph After
        R2[Researcher 3 modes] --> GAUNT[9-test Gauntlet]
        GAUNT --> CR2[Code reviewer]
        CR2 --> RISK2[Risk Engine]
        RISK2 --> PAPER2[Paper to Live]
    end

    PAPER1 -->|migrate| R2
```

### Schema Migration Mechanism (resolves flow #24)

- Numbered, idempotent migration files (`migrations/0001_*.sql` …), applied by a dedicated runner **before the scheduler starts** (compose dependency order).
- `schema_version` table records applied migrations; startup assertion: code's expected version == DB version, else refuse to start.
- Deploy with open live positions: pause dispatch → drain in-flight agent sessions → executor refuses while orders in `sent` → migrate → restart → **reconcile positions** → resume.

### New Ledger Tables

```sql
-- Coordination (Honker manages internally)
-- _honker_live, _honker_dead, _honker_stream_consumers (auto-created)

-- Integrity
conflicts, schema_version

-- Data Team
data_requests, data_catalog, sentiment_signals, listings

-- Risk Engine
risk_limits, risk_snapshots, drawdown_tracker, circuit_breaker_log

-- Execution Layer
orders, reconciliation_log, fee_schedule

-- Research Layer
experience_store, forbidden_directions, research_allocation

-- Factor Registry
factor_registry, factor_correlations

-- Research Quality Loop
gauntlet_results, gauntlet_calibration, yield_metrics

-- Learn Module
lessons, strategy_outcomes, strategy_health

-- Observability
traces, spans

-- System Evaluation
system_metrics

-- Regime
regime_snapshots

-- Launch / Capital
launch_config, capital_allocation
```

**Total: 30 new tables** (+ 3 Honker internal). Removed vs the pre-audit list: `raw_sentiment_text`, `prompt_experiments`, `strategy_attribution` (deferred subsystems), `lessons_vec`/`forbidden_vec` virtual tables (sqlite-vec dropped). Added: `conflicts`, `schema_version`, `listings`, `orders`, `reconciliation_log`, `fee_schedule`. Plus migrations on v1 tables: provenance columns (0002), `signals.idempotency_key` (0003).

---

## 12. IMPLEMENTATION PHASES

> **Rewritten 2026-06-10:** the old plan never scheduled its own CRITICAL items (SDK migration, typed tools, Code Reviewer, observability, capital allocator, deadman, executor) while spending 4 weeks on the now-deferred sentiment pipeline and 2 on CCXT. This plan builds the money path in dependency order. Live capital is gated on the **pre-launch checklist** at the end, not on a calendar date.

```mermaid
gantt
    title Kubera v2 Implementation
    dateFormat  YYYY-MM-DD
    axisFormat  %b %d

    section Phase 0 Foundation
    Billing verification + model alias config :crit, p0a, 2026-06-15, 1d
    External deadman + alert channels      :crit, p0b, 2026-06-15, 1d
    WAL/busy_timeout connection factory    :p0c, 2026-06-16, 1d
    Migration runner + schema_version      :p0d, 2026-06-16, 2d
    Honker integration (pinned, fallback flag) :p0e, 2026-06-18, 5d
    Agent SDK migration + typed tools      :crit, p0f, 2026-06-18, 7d
    Spans/traces + cost tracking + spend breaker :p0g, 2026-06-23, 4d
    Seed stores + risk limits + fee schedule :p0h, 2026-06-25, 3d

    section Phase 1 Gauntlet and Risk
    Backtest cost model (fees+funding hourly) :crit, p1a, 2026-06-29, 5d
    Tiered gauntlet incl DSR               :p1b, 2026-07-02, 8d
    Retroactive v1 calibration run         :p1c, 2026-07-10, 2d
    CVaR + risk limits + drawdown tracker  :p1d, 2026-07-06, 5d
    Circuit breakers + composition + recovery :p1e, 2026-07-10, 5d
    Position sizing + executable rounding  :p1f, 2026-07-14, 3d
    Capital allocator                      :crit, p1g, 2026-07-15, 3d
    Operator override CLI                  :p1h, 2026-07-17, 2d

    section Phase 2 Research Loop Live (paper)
    Researcher prompt v2 + calibration block :p2a, 2026-07-20, 5d
    Pre-flight in submit tool + sandbox(AST) :p2b, 2026-07-20, 4d
    Code Reviewer agent + seeded-bug bench :crit, p2c, 2026-07-24, 5d
    Paper trading on HL testnet            :p2d, 2026-07-27, 7d
    Variation/combination modes            :p2e, 2026-08-03, 5d
    Analyst (lesson extraction + investigation) :p2f, 2026-08-05, 5d
    RESEARCH LOOP RUNNING end-to-end (paper) :milestone, 2026-08-10, 0d

    section Phase 3 Execution Layer
    Order state machine + cloids           :crit, p3a, 2026-08-10, 7d
    Position reconciler                    :crit, p3b, 2026-08-17, 4d
    WS listener + event-driven risk        :p3c, 2026-08-19, 5d
    Rate-limit budget + sub-accounts       :p3d, 2026-08-24, 3d
    scheduleCancel deadman + degraded mode :p3e, 2026-08-26, 3d
    Full sandbox (process isolation)       :p3f, 2026-08-24, 4d
    Secrets + host hardening + Tailscale   :p3g, 2026-08-28, 2d
    Data Agent + request pipeline + QA     :p3h, 2026-08-17, 10d

    section Phase 4 Learn and Registry
    Lessons + contrastive extraction       :p4a, 2026-08-31, 7d
    Factor registry + correlations         :p4b, 2026-09-07, 5d
    Yield metrics + weekly review tooling  :p4c, 2026-09-10, 3d

    section Phase 5 Live Capital
    Pre-launch checklist verification      :crit, p5a, 2026-09-14, 5d
    First human-signed live strategy       :milestone, 2026-09-21, 0d
```

| Phase                   | Focus                                                                                                   | Effort  | LLM Cost                 |
| ----------------------- | ------------------------------------------------------------------------------------------------------- | ------- | ------------------------ |
| **0: Foundation**       | Billing, deadman, WAL, migrations, Honker, **Agent SDK + tools**, observability, spend breaker, seeding | 2 weeks | ~$1 (verification calls) |
| **1: Gauntlet + Risk**  | **Cost model**, tiered gauntlet + DSR, v1 calibration, breakers, **allocator**, operator CLI            | 3 weeks | $0                       |
| **2: Research Loop**    | Prompts, pre-flight, **Code Reviewer**, testnet paper, modes, Analyst                                   | 3 weeks | Low (loop starts)        |
| **3: Execution Layer**  | **Order machine, reconciler, WS risk, deadman legs 1+3, sandbox, secrets** + Data Agent                 | 3 weeks | Low                      |
| **4: Learn + Registry** | Lesson extraction, factor registry, yield review                                                        | 2 weeks | Low                      |
| **5: Live Capital**     | Pre-launch checklist → first signed strategy                                                            | 1 week  | —                        |

**Total ≈ 14 weeks.** Deferred subsystems (appendix) are NOT scheduled — each enters the backlog only when its trigger fires.

### Pre-Launch Checklist (gates first real dollar — every box checked, no exceptions)

- [ ] Billing verified drawing Max credit pool (Phase 0)
- [ ] Reconciliation running (startup + 5-min) and tested against an induced mismatch
- [ ] Order state machine: kill -9 during `sent` recovers correctly on restart (tested)
- [ ] scheduleCancel verified firing on testnet after process kill
- [ ] External deadman: pulled network cable → phone alert received
- [ ] Strategy sandbox: secrets unreadable from strategy process (tested with a probe strategy)
- [ ] Dashboard reachable ONLY via Tailscale; signoff second factor works
- [ ] API wallet cannot withdraw (verified on-venue)
- [ ] Hard spend breaker trips on simulated runaway
- [ ] Breaker composition: venue-outage + daily-loss co-fire resolves to degraded mode (tested)
- [ ] WAL assertion passes; Litestream restore test completed
- [ ] Retroactive calibration reviewed; thresholds confirmed or adjusted
- [ ] Code Reviewer ≥ 8/10 on seeded-bug benchmark

---

## APPENDIX: DEFERRED SUBSYSTEMS (Contingency Playbook)

Each entry: what was cut, the observable trigger that re-justifies it, and entry requirements. Nothing here is scheduled; triggers convert review-cycle additions into a playbook instead of build debt. (Kept despite audit cut recommendations, by operator decision 2026-06-10: Honker, Data Agent, LLM lesson extraction, trace/span hierarchy — those are in the main spec.)

| #   | Subsystem                                    | What it was                                                                                                                                                                                              | Trigger to re-add                                                                      | Entry requirements                                                                                                                                                                                                                                                |
| --- | -------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| D1  | **3-layer sentiment pipeline**               | Retail (X/Reddit/FinBERT, L/S ratios, LunarCrush) + institutional (ETF flows, COT, Nansen, Glassnode) + regulatory (FOMC/SEC/political X via Haiku); raw_sentiment_text + multi-source sentiment_signals | A gauntlet-worthy hypothesis that needs a sentiment input (a real data_request)        | (a) PIT insert-only z-scores; (b) per-source cost approved — X stream ~$100-200/mo, Glassnode/Nansen/LunarCrush paid; (c) sentiment text treated as untrusted in injection model; (d) raw-text retention 90d; (e) FinBERT needs 4GB droplet or Haiku-only scoring |
| D2  | **Look-ahead detection layers**              | Ticker-swap test, temporal performance cliff, cross-model disagreement (needs second model vendor), newly-listed-asset validation, explicit embargo windows                                              | Paper/live collapse pattern consistent with training-cutoff contamination              | Build temporal-cliff plot FIRST (pure SQL); cross-model needs a budgeted second vendor                                                                                                                                                                            |
| D3  | **Monoculture extra gates**                  | Factor-attribution R² (<0.7), PCA concentration (PC1>40%), drawdown-sync alert (>60% same week)                                                                                                          | >15 active strategies, or >60% of book drawing down together despite corr gate         | R² gate requires building crypto factor return series (1-2 wks) — budget it. (AST structural novelty is NOT here — it remains a graduated gauntlet test, §4, trigger: registry > 20 factors)                                                                      |
| D4  | **Drift ensemble + Bayesian + health score** | ADWIN/Page-Hinkley/BOCPD 2-of-3 voting; Normal-Gamma posterior over true Sharpe; 5-component daily health score; strategy_attribution table                                                              | >10 live strategies, or a decay the simple monitors caught too late at meaningful size | Needs enough daily observations for power — verify n before building                                                                                                                                                                                              |
| D5  | **Embeddings + sqlite-vec**                  | float[1536] lesson/forbidden embeddings, 4-signal weighted retrieval (semantic 35/temporal 25/importance 20/context 20), 0.92 dedup automerge, 0.85 pre-flight similarity                                | Lesson citation rate flat/falling with corpus >300                                     | Brute-force NumPy cosine first (<10ms at this scale); sqlite-vec only if measured latency demands; name + budget the embedding provider                                                                                                                           |
| D6  | **Prompt golden-set + canary**               | 20-task golden set, A/B prompt_experiments table, 20%/48h canary                                                                                                                                         | >200 sessions/week                                                                     | —                                                                                                                                                                                                                                                                 |
| D7  | **CCXT multi-venue**                         | Binance/OKX order routing, balance reconciliation, per-venue risk                                                                                                                                        | >$10k at risk on HL, or HL distress signals                                            | Venue choice is coupled to jurisdiction (GAP-0) — re-decide together                                                                                                                                                                                              |
| D8  | **4-stage capital ramp**                     | micro ($500-1k) → small ($2.5-5k) → full ($10k+) with per-stage PSR/trade-count gates                                                                                                                    | Capital >$25k (stage statistics become meaningful)                                     | Keep human signoff at FIRST real dollar regardless of staging                                                                                                                                                                                                     |

---

## APPENDIX: GAP / OE REFERENCE INDEX

The GAP-* and OE-* identifiers cited throughout originate from the 2026-06-03/04 audits. Identifiers still referenced in this document:

| ID        | Topic                                                                                                                                                                  | Where addressed                                                                             |
| --------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| GAP-0     | Venue & jurisdiction (added 2026-06-10)                                                                                                                                | Top of doc                                                                                  |
| GAP-1/8   | Cold-start seeding                                                                                                                                                     | §9                                                                                          |
| GAP-2     | Breaker recovery conditions                                                                                                                                            | §2 L3                                                                                       |
| GAP-3     | DuckDB lock contention                                                                                                                                                 | §10b                                                                                        |
| GAP-4     | Analyst LLM priority reservation                                                                                                                                       | §2 / §7 (NOTE: old text also used "GAP-4" for the researcher race — that is flow #4, fixed) |
| GAP-6     | Mutation budget                                                                                                                                                        | §3                                                                                          |
| GAP-7     | Stationarity test                                                                                                                                                      | §4                                                                                          |
| GAP-10    | Dual-source critical feeds                                                                                                                                             | §1                                                                                          |
| GAP-12    | CVaR over VaR                                                                                                                                                          | §2                                                                                          |
| GAP-13    | Risk check latency                                                                                                                                                     | §2                                                                                          |
| GAP-14    | Position netting                                                                                                                                                       | §2                                                                                          |
| GAP-15/19 | Venue concentration                                                                                                                                                    | §10b + GAP-0                                                                                |
| GAP-16    | quality_notes cross-ref                                                                                                                                                | §1                                                                                          |
| GAP-17    | 3x cost sensitivity                                                                                                                                                    | §4                                                                                          |
| GAP-18    | Fallback strategies                                                                                                                                                    | §7                                                                                          |
| GAP-20    | Poll-cycle integrity checks                                                                                                                                            | §1                                                                                          |
| OE-1..8   | Overengineering cuts from 2026-06-04 audit (roles merged, MAB→round-robin, 15→9 tests, 3 DBs→1, 8→4 agents, discrete regimes→continuous, evolutionary framing dropped) | Audit notes inline at each site                                                             |

Unreferenced IDs from the original 20-gap list were resolved before this revision and their notes removed.
