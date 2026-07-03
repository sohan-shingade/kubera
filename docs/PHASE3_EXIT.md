# Phase 3 Exit Criteria — Execution Layer

Source of truth: `KUBERA_V2_DESIGN.md` §1 (Data Team — Data Agent, Data QA, request
pipeline, lines ~659-996), §2b (Execution Layer — order state machine, position
reconciliation, rate-limit budget, WS listener, 3-leg deadman, sandboxing, secrets,
lines ~1197-1315), §4 flow #6 (`kub market add`, line ~3150), §12 phase plan p3a-p3h
(lines ~3459-3467), pre-launch checklist (lines ~3490-3504); `KUBERA_V2_IMPL_PLAN.md`
deltas **D-2** (API wallet 180-day expiry rotation + pruned-agent nonce replay risk),
**D-3** (nonces per signer, one API wallet per sub-account), **D-4** (`orderUpdates`/
`userEvents` have no WS snapshot semantics — the 5-min REST reconciler is load-bearing,
not belt-and-suspenders; `userFills` does resend an `isSnapshot:true` history and is
recoverable/dedupe-by-`tid`), **D-7** (testnet faucet requires an operator mainnet
deposit first — anti-bot), **D-8** (economic-liveness alerts: no-fills-while-live,
position drift, fee-rate drift — "running bot ≠ trading bot").

Written prospectively 2026-07-02, before build, by exec-core (task board P3-DOC),
mirroring the same header/scope/checkbox convention `PHASE0/1/2_EXIT.md` used
retroactively. Boxes start unchecked `[ ]` and are ticked in place by whichever
teammate lands the evidence (test file, commit, or run) — this doc is the single
completeness contract for Phase 3, not a plan that gets replaced by one.

Phase 3 is DONE when every box below is checked, with evidence.

## Scope decisions

**Venue/testnet scope (2026-07-02):** Phase 3 executes end-to-end on **Hyperliquid
TESTNET only**. Swapping paper's `SimFillSource` for the real `TestnetFillSource`
(the Phase-2 stub, `PHASE2_EXIT.md` E8 + design §2b) validates the full order-lifecycle
plumbing — cloid persistence, state machine, reconciler, WS listener, rate-limit
budget, 3-leg deadman — against a real (if thin) venue, with **zero real capital at
risk**. Mainnet order placement, `micro_live`/`live_real` capital, and the human
live-signoff gate remain **Phase 5 (Live Capital)**; testnet books are thin and never
calibrate execution cost (design already states this — the faucet-requires-mainnet-
deposit gotcha, D-7, is what's new). This mirrors the Phase 2 precedent (sim first,
real venue deferred one phase) and keeps the money path gated behind the pre-launch
checklist (design §12), not a calendar date.

**Sandbox scope:** Phase 2 shipped layer 1 (AST denylist) + a partial layer 2 (empty-
env subprocess) — see `PHASE2_EXIT.md` E4. Phase 3 completes layer 2 per §2b: separate
OS user, read-only filesystem except a per-run scratch dir, and a network-egress
block. This is the same sandbox process that runs Data Agent ETL scripts (egress
whitelisted to data hosts only, per §1) — one sandbox, two callers.

**Kept-per-audit subsystems relevant here:** Data Agent and trace/span hierarchy were
both audit-cut-recommended-but-kept by Sohan's 2026-06-10 decision (`KUBERA_V2_AUDIT.md`
scope; see design line ~66, ~3510) — Phase 3 builds Data Agent for real (§1) rather
than treating it as deferred.

**Operator-dependent boxes** are marked **(OPERATOR)** below — same convention
`PHASE2_EXIT.md` used for weight-recompute (E3). These cannot be closed by an
autonomous build agent; they need Sohan (or whoever holds the venue/infra accounts).

## Order state machine + cloids (`execution/`)

- [ ] **E1 migration 12** — `orchestrator/migrations.py` `_m012_...`: `orders` table
      (cloid PK = `SHA256(strategy_id||intent_seq)`, state enum
      `intent|sent|acked|partial|filled|cancelled|unknown|not_found`, exchange_oid,
      filled_size, avg_fill_px, fees_paid — exact column set per §2b) and
      `reconciliation_log` table (recon_id PK, ts, market, ledger_size, exchange_size,
      delta_usd, action `none|halted_strategy|paged`, resolved_at). Idempotent,
      numbered, appended to `MIGRATIONS`, tested like migrations 1-11 (column-existence
      guards, no destructive ALTERs). Board: P3-MIG (#2).
- [ ] **E2 order state machine core** — `execution/order_machine.py`: implements the
      §2b lifecycle exactly (`intent --> sent --> acked --> {filled,partial}`,
      `sent --> unknown` on crash/timeout, `unknown --> {acked, not_found}` on
      resolution, `partial --> {filled, cancelled}`); **persists `intent` BEFORE
      send** (rule 1); rejection taxonomy (rule 3) — tick/lot precision -> fix + retry
      once, `post-only would match` -> reprice or abort, insufficient margin -> abort +
      alert, reduce-only violation -> abort + reconcile. Consumes an
      `execution/__init__.py`-defined exchange-client Protocol (interface contract with
      market-io's `hl_client.py` — see INTERFACE note on board task #3/#5). Board:
      P3-OSM-1 (#3).
- [ ] **E3 startup resolver + graceful shutdown drain** — `execution/resolver.py`:
      on startup, resolves every `unknown`/`sent` order against the exchange BEFORE any
      new trading (rule 2); an order not found on the exchange = never sent = safe to
      mark `not_found` and optionally retry once; an order found = transitions to its
      real state; **never retries an unresolved order** (the double-position bug).
      Graceful shutdown refuses to exit while any order is in `sent` state, finishing
      resolution first (rule 4). Board: P3-OSM-2 (#4), blocked by E2.

## Hyperliquid client + WS + rate limiting (`execution/`, owned by market-io)

- [ ] **E4 HL client wrapper** — `execution/hl_client.py`: `hyperliquid-python-sdk`
      0.24+ / coincurve (IMPL_PLAN stack pin), **one API wallet (agent key) per
      sub-account/process** (D-3, cannot withdraw by construction per §2b Secrets
      Design), atomic ms-timestamp-seeded nonce counter **per signer** (D-3), and a
      `key_expiry` check surfaced to the daily ops alert (D-2 — HL API wallets expire
      at max 180-day validity; pruned/expired agents drop their nonce set, so an
      expired key must never be reused — replay risk). Board: P3-HLC (#5, owned by
      market-io).
- [ ] **E5 websocket listener** — `execution/ws_listener.py`: subscribes HL price feed
      + `userFills` + `orderUpdates`; ping/pong heartbeat; on reconnect, resubscribes
      and REST-snapshot-reconciles any gap. Per D-4: `userFills` resends an
      `isSnapshot:true` history on resubscribe (fills recoverable, dedupe by `tid`);
      `orderUpdates`/`userEvents` have **no snapshot semantics** — order-state gaps are
      real, so the listener treats the 5-min REST reconciler (E8) as load-bearing, not
      a backstop. No WS data for >60s -> stale-price breaker fires (halt pair) via the
      reserved REST budget (E6). Board: P3-WS (#6, owned by market-io).
- [ ] **E6 rate-limit budget manager** — `execution/ratelimit.py`: tracks
      requests-spent vs volume-earned quota per (sub)account (HL: 1 req / 1 USDC
      cumulative volume + 10k initial buffer, then 1 req/10s); alerts at 50% burn-rate
      imbalance; reserves the cancel headroom (`min(limit+100k, 2x limit)`) exclusively
      for breaker/deadman actions — normal order flow never touches it; enforces one
      sub-account per strategy (separate limits + isolated margin); market-data pulls
      go through info endpoints on a non-trading path. Board: P3-RLB (#7).

## Deadman + reconciler + event-driven risk

- [ ] **E7 scheduleCancel deadman + degraded mode** — `execution/deadman.py`: leg 1,
      HL native `scheduleCancel` scheduled at T+10min and pushed forward every tick
      (process death -> venue cancels all resting orders itself); leg 3, position
      policy — positions <=$500 notional may ride until human intervention, above that
      the degraded-mode loop (breaker priority 3) flattens via reduce-only IOC using
      the reserved cancel budget (E6). (Leg 2, external Healthchecks.io ping, already
      shipped Phase 0 — `tests/test_deadman.py`; this box is legs 1+3 only, per design
      line ~3164.) Board: P3-DM (#8, owned by market-io).
- [ ] **E8 position reconciler** — `execution/reconciler.py`: on startup (before any
      trading) and every 5 minutes (risk_snapshot cron), fetches exchange positions +
      open orders, diffs against `capital_allocation`/`orders`; mismatch -> halts new
      orders for affected strategies, writes a `reconciliation_log` row (E1), pages
      operator if `delta_usd` > $50 notional. The Risk Engine reads reconciled state,
      never raw ledger belief. Board: P3-REC (#9, owned by recon-risk).
- [ ] **E9 event-driven risk wiring** — every WS fill event triggers risk checks (liq
      distance, daily loss, drawdown) synchronously off the event, not just the 5-min
      cron, and updates the `orders` table + paper-live consistency accumulation (§2b
      WS Layer, last bullet). Board: P3-EDR (#10, owned by recon-risk).

## Paper -> testnet swap

- [ ] **E10 TestnetFillSource** — the Phase-2 `TestnetFillSource` stub (raises
      `NotImplementedError`, `PHASE2_EXIT.md` E8) is implemented behind the same
      `PaperFillSource` seam: places real orders on HL testnet through the order state
      machine (E2/E3) and HL client (E4). Requires an **(OPERATOR)** mainnet
      micro-deposit to unlock the testnet faucet first (D-7 — anti-bot; do this early,
      it blocks any testnet order placement). Board: P3-TFS (#11).

## `kub market add` (flow #6)

- [ ] **E11 `kub market add` CLI** — `orchestrator/cli.py`: `kub market add
      DOGE-PERP` downloads candles + funding (reusing `datax/` backfill machinery),
      registers the market in the data catalog + `listings`, and updates the
      researcher prompt's data-inventory block (design line ~3150, flow #6). Board:
      P3-KMD (#12, owned by recon-risk).

## Sandbox + secrets

- [ ] **E12 full process-isolation sandbox** — completes the §2b Sandboxing table on
      top of Phase 2's AST + empty-env layer (`PHASE2_EXIT.md` E4): strategy code runs
      in a **separate OS user** via subprocess, filesystem read-only except a per-run
      scratch dir, **no network egress** from the strategy process (market data passed
      in as arrays, signals out as a result file — the strategy never talks to the
      network). Same sandbox process runs Data Agent ETL scripts (egress whitelisted to
      data hosts only). Property/integration tests: a probe strategy attempting a
      socket connection or a filesystem escape outside scratch is blocked. Board:
      P3-SBX (#13, owned by data-sandbox).
- [ ] **E13 secrets runtime + key-expiry ops alert** — Doppler injects secrets as env
      into the orchestrator/executor processes **only** (never the sandbox, E12);
      fetched at process start; Doppler unreachable on restart -> processes start in
      HALT mode and page. Rotation: quarterly + immediately on incident, documented in
      a one-page runbook entry. Host hardening: SSH key-only, no root login, ufw
      default-deny inbound (SSH + Tailscale only), fail2ban, unattended-upgrades.
      `key_expiry` daily ops alert wired from E4's HL client check (D-2).
      **(OPERATOR)**: Doppler account provisioned, Tailscale installed on the droplet,
      SSH hardening applied to the actual host. Board: P3-SEC (#14, owned by
      data-sandbox).

## Data Agent (`data/` or equivalent, §1)

- [x] **E14 Data Agent role + request pipeline** — one Sonnet LLM agent per
      `data_request`; receives the structured request with an exact required-column
      schema (design lines ~767-804); outputs a **committed** ETL script (not
      ephemeral code), matching the existing `download_*.py` pattern. Dedup via
      `(source, symbol, date_range)` cache key (design line ~640); duplicate requests
      bump priority and append to `blocked_strategies` rather than re-enqueueing
      (design lines ~818-846). Board: P3-DAG-1 (#15, owned by data-sandbox).
      Evidence: migration 13 (`data_requests`), `datax/requests.py`,
      `datax/data_agent.py`, `prompts/data_agent_v1.md`, researcher
      `request_data` tool in `orchestrator/agent_tools.py`;
      `tests/test_migration_13.py` + `tests/test_data_agent.py` (RED-first).
- [x] **E15 deterministic ETL runner + Data QA gate** — the Data Agent **writes**
      scripts; it never executes them (design line ~806, closes the fabricated-data
      gap). A deterministic runner executes registered scripts (also on their update
      schedule) inside the E12 sandbox with no secret access, loading into the data
      store; Data QA (schema check, gap detection, per design's Data QA pipeline)
      validates before catalog entry. Freshness cron pauses strategies whose dataset is
      stale >2x its update schedule (design line ~3156, existing staleness monitor
      extended to Data-Agent-sourced tables). Board: P3-DAG-2 (#16, owned by
      data-sandbox).
      Evidence: `datax/etl_runner.py` (run_etl_request + due_for_refresh),
      `datax/qa.py` qa_dataset gate, `research/sandbox.py` _ETL_RUNNER
      (etl(params) contract for mode="data_agent"), inventory hook extended
      in `scripts/gen_data_inventory.py`; `tests/test_etl_runner.py`
      (RED-first). NOTE: staleness surfaces as a QA soft flag +
      due_for_refresh discovery; the strategy-pausing freshness CRON wiring
      is scheduler-side and was scoped out of the #16 canonical spec —
      flagged to team-lead for a follow-up board item.

## Monitoring

- [ ] **E16 economic-liveness alerts (D-8)** — ~100-line monitor: no fills in N hours
      while strategies are live, position drift vs ledger belief, fee-rate drift vs
      fill history ("running bot != trading bot" — process-health monitoring alone
      misses this failure class). Fires into the same alert channel as breakers/deadman
      (§2b / §8 Observability). **(OPERATOR)**: phone alert receipt verified for at
      least one induced economic-liveness failure, same verification pattern as Phase
      0's deadman fail-alert. Board: P3-ELA (#17).

## Test hygiene

- [ ] **E17 flint test hygiene** — the one known pre-existing flint-serve test failure
      tolerated since Phase 0 (`PHASE0_EXIT.md` era) is made self-sufficient (mocked or
      restructured so it no longer depends on external flint state), so Phase 3's E18
      suite run can require **zero** tolerated failures instead of one. Board: P3-TH
      (#18).

## System invariants (every box, no exceptions)

- [ ] **E18 suite + DB discipline** — full `pytest tests/` green with **zero**
      tolerated failures (E17 removes the one Phase 0-2 carried over). `firm/ledger.db`
      and `firm/market_data.db` md5 UNCHANGED by the suite (temp DBs per the house
      fixture pattern). **No live network calls in tests** — the HL SDK client, WS
      connections, and any exchange HTTP boundary are mocked; **no test ever places a
      real exchange order**, testnet included (E10's real-testnet path is exercised
      outside pytest, e.g. a manual/CI-gated script, never inside the suite). Hermetic
      agent sessions preserved for the Data Agent (`setting_sources=[]`, `tools=[]`).
      `ANTHROPIC_API_KEY` never touched; `KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST` never
      set. Board: P3-VERIFY (#19), blocked by E1-E17.
- [ ] **E19 fresh-eyes adversarial review** — independent reviewer agents over: order
      state machine race conditions (crash between persist/send/ack — E2/E3), reconciler
      false-negatives and the halt-on-mismatch path (E8), full process-isolation
      sandbox escape (E12 — not just the AST layer), secrets unreachability from the
      sandboxed Data Agent runner and the strategy process (E12/E13), rate-limit budget
      exhaustion handling (E6), each deadman leg's failure mode independently (E7).
      Every real finding bug-looped (RED->GREEN) to zero. Board: P3-VERIFY (#19).
- [ ] **E20 commit + roadmap** — clean commit series tagged `(P3)`; tracked tree
      clean; `python scripts/progress.py` regenerated (`docs/ROADMAP.md` shows P3 done)
      and `python scripts/progress.py --check` exits 0. Board: P3-VERIFY (#19).

## Relationship to the Pre-Launch Checklist (design §12)

Phase 3 does **not** gate live capital — that remains the separate Pre-Launch
Checklist, verified at Phase 5 against mainnet/production conditions. But several
checklist items get their **first** verification here, on testnet, as a byproduct of
E1-E20: order state machine kill-9-during-`sent` recovery (E3), `scheduleCancel`
firing after a killed process (E7), sandbox secret-unreachability via a probe strategy
(E12/E13). Phase 5 re-verifies these against the real venue/host, not just testnet;
passing here is necessary, not sufficient.

## Discipline (binding on every build agent)

- RED-first per `CLAUDE.md` bug loop; new code lands with failing-test-first evidence.
- python3.11 (`/opt/homebrew/bin/python3.11`); tests use temp DBs, NEVER
  `firm/ledger.db`.
- Never set `KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST`. Never touch `ANTHROPIC_API_KEY`.
- No live network calls in any test; mock at the HTTP/SDK boundary. No test ever
  places a real exchange order — testnet or mainnet.
- Claude Agent SDK only for any LLM call (Data Agent included) — never raw anthropic
  SDK (bills API, not Max credit).
- Thresholds/budgets/schedules come from tables (`risk_limits`, `fee_schedule`,
  `launch_config`), not constants.
- Surgical changes (Karpathy rules); new code in `execution/` (this phase's new
  package); v1/v2 modules from prior phases adapted in place, not duplicated.
