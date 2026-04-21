# 01 — Vision and Principles

## The vision in three sentences

Kubera is a holding company that runs one or more fully-autonomous quant trading firms. Each firm trades a single platform end-to-end — generating hypotheses, writing strategy code, backtesting, paper-trading, promoting to live capital — without human intervention **except** for the final gate into live_real. The holding company provides governance, shared risk ceilings, and the operator console; each firm runs its own research agenda and owns its own funnel.

## Why "firm per platform" and not "pool of generalist agents"

Three cumulative reasons:

### 1. A platform is a dialect.

Flint and QuantConnect both let you write a Strategy class and get a backtest result, but the **dialect** of each is different enough that a generalist agent fluent in both would underperform a specialist. Consider: `ctx.get_funding_rates(market, lookback)` (Flint) vs `self.History(symbol, lookback, Resolution.Hour)` (QuantConnect). Same concept, different API surface, different idiomatic patterns, different gotchas. Researchers who live in one framework develop the fluency that produces novel ideas. A generalist spends tokens on translation.

### 2. Different platforms trade different asset classes with different regulatory posture.

Flint: crypto perps, no KYC/AML regulatory overhang at the venue level (the operator's regulatory posture is a separate matter), 24/7 markets, no uptick rules, no PDT limits, no corporate actions. QuantConnect: US equities, earnings releases, SEC filings, FINRA rules, market-open/close liquidity patterns, borrow-availability constraints on shorts, dividend adjustments. **A researcher thinking about both at once is thinking about nothing clearly.** Specialization tightens the mental model.

### 3. Different research populations.

The alpha sources are different. In crypto perps: funding-rate dynamics, cross-venue spreads, liquidation cascades, on-chain activity, exchange outage recoveries. In US equities: factor zoo residuals, SUE / PEAD, reconstitution flows, analyst revision breadth, short-interest-change, insider-transaction clusters. **Overlap is thin.** A research agenda that tries to cover both either becomes too generic to be useful or too scattered to produce anything.

## Principles

Rules we follow even when they're inconvenient:

### P1. Each strategy has ONE framework-native implementation artifact.

No more pseudocode in `signal.json` as the primary implementation source. If Flint is the platform, the implementation is a Flint `Strategy` subclass written by the researcher, validated by Flint's existing AST loader, and executed by the same `BacktestEngine` in backtest and paper. **Intent and execution are the same file.** This kills the template-mismatch class of bug permanently.

### P2. Data provenance is platform-local.

Each firm queries only its platform's data store. Flint firm reads `data/flint.duckdb`; QC firm will read QC's object store. **No cross-firm data access.** If two firms genuinely need the same dataset (e.g. Fed-calendar), it's replicated into each firm's store rather than shared through a coordination layer. Copy cheap, coordinate expensive.

### P3. Agents are typed by `(role, platform)` pairs.

An agent is never just "researcher" — it's `researcher_flint` or `researcher_qc`. The scheduler dispatches to agents whose `platform` matches the work item's `platform`. This makes ledger queries trivial and prevents the "which kind of researcher is this?" ambiguity.

### P4. The holding company owns governance, the firm owns strategy.

What the holding company controls:
- **Capital allocation ceilings** per firm (e.g. Flint firm: $10M max gross, QC firm: $20M max gross)
- **Daily token budget** per firm (crude proxy for research burn rate)
- **Kill switches** — `firm/HALT` pauses all firms; `firm/HALT_<platform>` pauses one
- **Live-real signoff** — the only non-automated transition. Human CIO must click-to-confirm before any firm's strategy takes real capital
- **Audit / ledger** — single append-only source of truth

What each firm controls:
- Its own research agenda
- Its own strategy pool
- Its own auto-promotion rules (per-firm `promotion_rules` table rows)
- Its own risk profile for paper/live_simulated (within the holding ceiling)
- Its own reconciliation and attribution logic

### P5. The automation stops at `live_real`.

Every other stage transition is automated: submitted → under_review → approved → backtested → paper_trading → live_simulated → live_pending_signoff. **Only `live_pending_signoff → live_real` is a human decision.** This is intentional, non-negotiable for the POC. If the operator wants zero-human trading, it's a deliberate one-line change with full visibility.

### P6. The ledger is append-only and platform-tagged.

Every row in `signals`, `strategies`, `sessions`, `positions`, `paper_fills`, `rejections`, `transitions` carries a `platform` column. No row is ever deleted (only marked `stage='killed'` or `active=0`). The ledger is the single source of truth for the holding company; any aggregate risk question is answerable by a SQL query over the ledger.

### P7. Research quality is enforced by peer review, not by templates.

Each firm has a QSD (Quant Strategy Director) that reviews every submitted signal for: hypothesis rigor (mechanism? friction? capacity?), multiple-testing honesty (prior art count? variant count?), preliminary-stats plausibility (does the claim reproduce via the same backtest the firm will run?). **QSD is stricter than the orchestrator validator.** Templates were a workaround for making code generation automatic; direct-code submission removes the workaround and restores QSD's ability to reject on substance.

### P8. Every role has a one-page spec.

If you can't explain what a role does in one page — inputs, outputs, stop conditions, escalation path — the role doesn't exist. A role is a *contract*, not a job title.

## Invariants we won't break

- **No agent has direct write access to live venue APIs.** Only a dedicated `live_executor` process (future, not built) may place real orders. Even then, it reads orders-to-place from the ledger and writes fills back; it does not make decisions.
- **No strategy runs with real capital that hasn't spent ≥30 days in paper AND ≥30 days in live_simulated.** Enforced by promotion rules, not hardcoded.
- **No token charge flows to Anthropic's API when Max plan is active.** `ANTHROPIC_API_KEY` must be unset before any `claude -p` invocation. Scheduler verifies at tick start.
- **No silent skip.** Any automated decision that results in "nothing happens" produces at least one log line explaining WHY. RUNBOOK §9.9 was a silent-skip bug that cost a full day.

## What "done" looks like

The migration is complete when:

1. A `platform` column exists on every relevant ledger table; all queries are platform-aware.
2. The Flint firm has at least 5 active agents: `researcher_flint_{alice,bob}`, `qsd_flint`, `qt_flint`, `tech_flint`, `risk_flint`, `ops_flint`, `reconciler_flint`. (Roles enumerated in [02-org-structure.md](./02-org-structure.md).)
3. A researcher can submit a strategy end-to-end without the template bridge firing. `classify_formula` and `generate_strategy_code` are deprecated and flagged for removal.
4. A full run produces at least one strategy that backtests to OOS Sharpe ≥ 1.0 (the original Phase 3 goal).
5. The architecture is observably platform-scoped: a fresh QuantConnect firm skeleton can be added without modifying Flint firm code.
