# Kubera v2 — Implementation Plan

> Produced 2026-06-11 from five parallel research tracks: Claude Agent SDK state, Hyperliquid dev stack, backtest/quant libraries, build-vs-buy landscape, and a v1 codebase inventory. Companion to `KUBERA_V2_DESIGN.md` §12 (phase plan) — this doc pins the *tech choices* and the *concrete Phase 0 task list*. Design doc remains the spec of record.

---

## 1. Stack Decisions (final)

| Layer | Choice | Why (research-backed) |
|---|---|---|
| Agent runtime | **`claude-agent-sdk`** (Python, June 2026 release, Py 3.10+) | CLI bundled with pip install — no Node, no separate `claude` binary on the droplet. `query()` per independent session; `output_format={"type":"json_schema",...}` forces validated structured output (internally a forced `StructuredOutput` tool call — exactly what the researcher submit path needs). `ClaudeAgentOptions(max_budget_usd=...)` gives a per-session spend cap — a third spend-breaker leg the design didn't know existed. |
| Agent auth | `CLAUDE_CODE_OAUTH_TOKEN` via `claude setup-token` (1-year token) | **`ANTHROPIC_API_KEY` takes precedence if set** — silently bills API. v1's `env.pop("ANTHROPIC_API_KEY")` pattern carries over to every SDK spawn, plus a startup assertion that the var is absent. |
| Exchange | **`hyperliquid-python-sdk` 0.24.x** (official) + **`coincurve`** | Official SDK covers everything §2b needs: `order(cloid=...)`, `schedule_cancel()`, `create_sub_account()`, `approve_agent()`, WS subs. No framework (hummingbot/nautilus/freqtrade/jesse) offers scheduleCancel + sub-accounts + SQLite + small footprint together — build-vs-buy research confirms thin custom executor. coincurve: ECDSA signing 45ms → <0.05ms. |
| Backtest engine | **Hand-rolled pandas/numpy, ~500 lines** | No library handles fee+half-spread+impact+hourly-funding natively; the cost model IS the product. 44k hourly rows is trivially small. vectorbt OSS (revived v1.0.0, Apr 2026) kept as independent cross-check of fill/fee math only. |
| Stats | `scipy`, `statsmodels` (ADF — use `autolag='BIC'`, pair with KPSS), **`arch`** (`StationaryBootstrap` for Monte Carlo — iid resampling of hourly returns is wrong, block bootstrap preserves autocorrelation) | DSR/PSR: **hand-roll ~50 lines** from Bailey & López de Prado closed forms (mlfinlab is £100/mo proprietary; quantstats lacks trial-count DSR). Trial count N read from our own SQLite trial log — which is the point. |
| Walk-forward | Hand-roll purge+embargo splitter (~30 lines); `skfolio.CombinatorialPurgedCV` only if CPCV ever needed | sklearn `TimeSeriesSplit(gap=)` has no purging; timeseriescv stale since 2021. |
| Dataframes | **pandas 2.x** (not polars) | Workload is megabytes; statsmodels/arch want pandas. |
| Historical data | HL REST `fundingHistory` (paginated, trivial) + `candleSnapshot` (recent ~208 days of 1h) + **Hydromancer Reservoir S3** (free, requester-pays: 1s OHLCV, fills, L2) for older backfill | **HL API caps at 5,000 candles/interval → 1h history only goes back ~208 days.** Official S3 archive has NO candles (L2 snapshots only, ~monthly lag). 1y+ hourly requires external archive. |
| Storage | SQLite WAL (v1 `ledger.py` adapted) + Litestream | Per design. v1 currently runs DELETE journal mode — WAL is a Phase 0 day-2 change. |
| Dashboard | Flask (v1 `dashboard.py` adapted) behind Tailscale | Per design. |
| Tearsheets | `quantstats-lumi` (maintained fork; original quantstats effectively dead) — optional, display only | Gauntlet-critical stats always computed in-house. |

**Total new third-party deps: 7** (`claude-agent-sdk`, `hyperliquid-python-sdk`, `coincurve`, `arch`, `scipy`, plus existing numpy/pandas/statsmodels/flask). Everything else hand-rolled or reused from v1.

---

## 2. Research Deltas → Design Doc Patches (apply before/while building)

Findings that change or sharpen the spec. Small edits, none structural:

1. **D-1 (data, blocking Phase 1):** §1 Data Team must include a **Reservoir S3 backfill step** — HL API alone cannot produce 1y hourly OHLCV (5,000-candle cap). Funding history via REST pagination is fine.
2. **D-2 (security, Phase 3):** HL **API wallets expire — max validity 180 days**. Add key-rotation to the runbook + a `key_expiry` check in daily ops alert. Also: pruned/expired agents drop their nonce set → **replay risk; never reuse agent keys**.
3. **D-3 (executor, Phase 3):** Nonces are **per signer**; one API wallet per sub-account/process (design already implies this — make it explicit). Atomic ms-timestamp-seeded counter per signer.
4. **D-4 (reconciler, validates design):** WS `userFills` re-sends an `isSnapshot:true` history on resubscribe (fills recoverable, dedupe by `tid`); but `orderUpdates`/`userEvents` have **no snapshot semantics** — order-state gaps are real. The 5-min REST reconciler is load-bearing, not belt-and-suspenders.
5. **D-5 (spend breaker, Phase 0):** Add **`max_budget_usd` per session** as breaker leg 0 (SDK-native), under the existing daily $15 / session-count breakers.
6. **D-6 (gauntlet, Phase 1, cheap):** "Profit Mirage" (arXiv 2510.07920): LLM-authored strategies show inflated backtest alpha on data *before* the authoring model's knowledge cutoff (memorized outcomes). **Weight OOS windows to post-cutoff data**; record authoring-model cutoff per strategy in the ledger.
7. **D-7 (testnet, Phase 2):** Faucet requires the address to have **deposited on mainnet first** (anti-bot). Do the small mainnet deposit early. Testnet books are thin — testnet validates plumbing, never execution-cost calibration (design already says this; faucet gotcha is new).
8. **D-8 (monitoring, Phase 0/3):** Add **economic-liveness alerts** (~100 lines): no fills in N hours while strategies live, position drift vs ledger, fee-rate drift vs fill history. "Running bot ≠ trading bot" — process-health monitoring misses this entire failure class.

External validation worth noting: Alpha Arena (real-money LLM perp trading on HL, late 2025) — losses traced to LLM-held sizing/leverage, not prediction quality. Kubera's deterministic-Python-owns-sizing boundary is the single most validated decision in the design.

---

## 3. v1 Reuse Map (from codebase inventory)

| v1 module | LOC | Verdict | v2 action |
|---|---|---|---|
| `orchestrator/ledger.py` | 435 | **ADAPT** | Add WAL+busy_timeout factory, real migration runner + `schema_version`, ~19 new tables from design |
| `orchestrator/scheduler.py` | 1,776 | **REWRITE** | `claude -p` subprocess → Agent SDK `query()`; dispatch loop logic ports over |
| `orchestrator/flint_bridge.py` | 830 | **ADAPT** | Walk-forward structure proven; swap engine for new cost-model engine; paper → HL testnet |
| `orchestrator/dashboard.py` | 1,967 | **ADAPT** | Keep Flask core; add reconciliation pane, spans, signoff 2nd factor; Tailscale-only |
| `orchestrator/validators.py` | 279 | **REUSE** | Extend with tiered-gauntlet checks |
| `orchestrator/__init__.py` (submission) | 437 | **REUSE** | Submission becomes typed SDK tool, logic stays |
| `orchestrator/cli.py` | 278 | **ADAPT** | Add signoff/trace/cost commands |
| `tests/` (13 files) | 3,986 | **KEEP** | All keep running; add SDK-mock + HL-mock suites |
| `scripts/download_*` | 1,072 | **REUSE** | Add Reservoir backfill + funding pagination scripts |

Net: ~60% of v1 carries forward. The two genuine rewrites (scheduler agent-spawn path, backtest engine) are exactly the two places the platform changed (SDK, venue).

---

## 4. Phase 0 — Concrete Task Breakdown (2 weeks, starts now)

Ordered by dependency; (D-n) = research delta applied.

### P0.1 Billing verification — **DAY 1, time-critical** (June 15 regime + old model pin retires 6/15)
- `pip install claude-agent-sdk`; `claude setup-token` → `CLAUDE_CODE_OAUTH_TOKEN` in Doppler.
- Startup assertion: `ANTHROPIC_API_KEY` absent from process env; scrub in the one SDK-spawn wrapper.
- One metered `query()` call, `max_budget_usd=0.50`, capture `ResultMessage.total_cost_usd`; confirm on console that zero API-key usage registered. Record result in ledger.
- Repin models: aliases per design (`claude-sonnet-4-6` style full names, never dated snapshots).

### P0.2 External deadman + alert channels — DAY 1
- Healthchecks.io ping in scheduler tick; phone alert path verified (pre-launch checklist item).
- Economic-liveness alert skeleton (D-8) — fires into same channel.

### P0.3 WAL connection factory — DAY 2
- `ledger.py`: `PRAGMA journal_mode=WAL`, `busy_timeout=5000`, keep FK enforcement + context manager. Bug-loop: test that concurrent writer + reader don't `SQLITE_BUSY`.

### P0.4 Migration runner + `schema_version` — DAYS 2-3
- Replace the 5 ad-hoc idempotent ALTERs with numbered migrations table; port existing ones as 001-005. New v2 tables land as migrations from here on.

### P0.5 Honker integration — DAYS 4-8
- Pinned version + polling fallback flag, per design §0. Durable offsets test.

### P0.6 Agent SDK migration + typed tools — DAYS 4-10 (parallel track, critical path)
- `orchestrator/agent_runtime.py` (new): single wrapper around `query()` — options: `permission_mode="dontAsk"`, explicit `allowed_tools`, `max_turns`, `max_budget_usd` (D-5), env scrub, `cwd` jail.
- Researcher submit path: in-process MCP server (`@tool`) for `submit_signal` with full JSON schema; QSD/Analyst structured verdicts via `output_format` json_schema.
- `PreToolUse` hook: deny-by-default tool firewall (second layer under `allowed_tools`).
- Port dispatch loop from v1 scheduler; sessions table gains `cost_usd`, `session_sdk_id`, `model` columns (migration 006).

### P0.7 Spans/traces + cost tracking + spend breaker — DAYS 9-12
- Trace/span hierarchy per design §8 (kept subsystem); `total_cost_usd` per session into spans.
- Hard breaker: daily $15 / 25 sessions / queue caps + per-session `max_budget_usd`. Simulated-runaway test (pre-launch item).

### P0.8 Seed stores + risk limits + fee schedule — DAYS 12-14
- `fee_schedule` seeded: HL base tier 4.5/1.5 bps taker/maker (verified current).
- Data backfill scripts: `fundingHistory` pagination (top 50 perps × 1y ≈ 18 paged calls each) + Reservoir S3 1h backfill (D-1) + `candleSnapshot` recent. Cross-check vs daily `asset_ctxs`.
- Mainnet micro-deposit to unlock testnet faucet (D-7) — do now, needed by Phase 2.

**Phase 0 exit criteria:** billing verified drawing credit pool; deadman alert received on phone; WAL assertion green; migrations 001-006 applied + reversible-tested; one real researcher session end-to-end through SDK with typed submit tool, cost recorded in spans; spend breaker trips in simulation; 1y hourly OHLCV+funding for top 50 perps in store.

---

## 5. Phases 1-5 — unchanged from design §12, with deltas applied

- **Phase 1 (gauntlet):** engine = hand-rolled per §1 stack; MC via `arch.StationaryBootstrap`; DSR hand-rolled w/ firm-wide trial log; ADF w/ BIC + KPSS pair; post-cutoff OOS weighting (D-6).
- **Phase 2 (research loop):** testnet faucet dependency front-loaded (D-7).
- **Phase 3 (executor):** official SDK + coincurve; one API wallet per sub-account (D-3); key-rotation runbook (D-2); reconciler unchanged — research confirms it's load-bearing (D-4). Steal edge-case handling from Hummingbot/Nautilus HL connector source (reference only, no runtime adoption).
- **Phases 4-5:** unchanged.

Pre-launch checklist in design §12 gains two boxes: **API-wallet expiry monitoring active** (D-2) and **economic-liveness alert fires on induced silence** (D-8).

---

## 6. Repo layout (v2 target)

```
kubera/
  orchestrator/            # v1 modules, adapted in place
    agent_runtime.py       # NEW — single SDK wrapper (P0.6)
    migrations/            # NEW — numbered SQL migrations (P0.4)
  execution/               # NEW Phase 3 — order_machine.py, reconciler.py, ws_listener.py,
                           #   ratelimit.py, deadman.py (~1-2k lines total)
  gauntlet/                # NEW Phase 1 — engine.py, costs.py, splits.py, dsr.py, mc.py
  datax/                   # NEW Phase 0/1 — reservoir_backfill.py, funding_backfill.py, qa.py
  tests/                   # v1 suite + new suites per module
```

Principle: new money-path code in new top-level packages with fresh test suites; v1 modules adapted in place so existing 4k LOC of tests keep guarding them.
