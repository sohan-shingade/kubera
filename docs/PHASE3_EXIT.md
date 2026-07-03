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

- [x] **E1 migration 12** — `orchestrator/migrations.py` `_m012_phase3_execution_tables`
      (line 605): `orders` table (cloid PK, state CHECK-enum
      `intent|sent|acked|partial|filled|cancelled|unknown|not_found`, exchange_oid,
      filled_size, avg_fill_px, fees_paid) and `reconciliation_log` table (recon_id PK,
      ts, market, ledger_size, exchange_size, delta_usd, action CHECK-enum
      `none|halted_strategy|paged`, resolved_at). Idempotent (`CREATE TABLE IF NOT
      EXISTS`), appended to `MIGRATIONS`. Evidence: commit
      `9f8ef5e1247b1d14cf13eb77f40e9384e320f11e` ("ledger: migration 12 — Phase 3
      execution tables (P3)"); `tests/test_migration_12.py` — 33 passed. Board: P3-MIG
      (#2).
- [x] **E2 order state machine core** — `execution/order_machine.py`: implements the
      §2b lifecycle exactly (`intent --> sent --> acked --> {filled,partial}`,
      `sent --> unknown` on crash/timeout, `unknown --> {acked, not_found}` on
      resolution, `partial --> {filled, cancelled}`); persists `intent` BEFORE send
      (rule 1); rejection taxonomy (rule 3) — tick/lot precision -> fix + retry once,
      `post-only would match` -> reprice or abort, insufficient margin -> abort +
      alert, reduce-only violation -> abort + reconcile. Evidence: commit
      `9c34adf7fdba09e5e11556a99dc609c5947a7077` ("execution: order state machine with
      idempotent cloids (P3)"); `tests/test_order_machine.py` — 54 passed. Board:
      P3-OSM-1 (#3).
- [x] **E3 startup resolver + graceful shutdown drain** — `execution/resolver.py`:
      on startup, resolves every `unknown`/`sent` order against the exchange BEFORE any
      new trading (rule 2); an order not found on the exchange = never sent = safe to
      mark `not_found` and optionally retry once; an order found = transitions to its
      real state; never retries an unresolved order (the double-position bug).
      Graceful shutdown refuses to exit while any order is in `sent` state, finishing
      resolution first (rule 4). Evidence: commit
      `dc7791af42fd1ecbf90b6e62feb72911706c3dfa` ("execution: startup order resolution
      + shutdown drain (P3)"); `tests/test_resolver.py` — 25 passed. Board: P3-OSM-2
      (#4).

**Schema-consolidation check (verifier addendum, P3):** migrations 12
(`orchestrator/migrations.py::_m012_phase3_execution_tables`, line 605), 13
(`_m013_data_requests`, line 659), and 14
(`_m014_catalog_adoption_and_recon_strategy_id`, line 706) all confirmed present
and appended to `MIGRATIONS`. `execution/ratelimit.py::apply_schema` (line 147) and
`execution/reconciler.py::ensure_episode_schema` (line 119) are both documented in
their module docstrings as intentionally-lazy, idempotent, column-guarded schema
functions owned outside the numbered-migration path (each module's own comment:
ratelimit.py "owns its own idempotent schema... rather than editing their
[migrations.py] file"; reconciler.py's two lifecycle columns are "added by
ensure_episode_schema()... the execution/ratelimit.py apply_schema precedent").
Migration 14 formalizes the reconciler side for fresh/migrated ledgers by calling
`ensure_episode_schema` itself (migration 14 docstring, part (b)), so a fresh
ledger doesn't depend on a reconciliation pass having run first. No inconsistency
found between the lazy runtime schema functions and the numbered migrations.

## Hyperliquid client + WS + rate limiting (`execution/`, owned by market-io)

- [x] **E4 HL client wrapper** — `execution/hl_client.py`: one API wallet (agent key)
      per sub-account/process (D-3, cannot withdraw by construction per §2b Secrets
      Design), atomic ms-timestamp-seeded nonce counter per signer (D-3), and a
      `key_expiry` check surfaced to the daily ops alert (D-2 — HL API wallets expire
      at max 180-day validity; pruned/expired agents drop their nonce set, so an
      expired key must never be reused — replay risk). Evidence: commit
      `91b8ee4d60246b78c0926835b202597b7ab5e745` ("execution: hyperliquid client
      wrapper with per-signer nonces (P3)"); `tests/test_hl_client.py` — 25 passed.
      Board: P3-HLC (#5, owned by market-io).
- [x] **E5 websocket listener** — `execution/ws_listener.py`: subscribes HL price feed
      + `userFills` + `orderUpdates`; ping/pong heartbeat; on reconnect, resubscribes
      and REST-snapshot-reconciles any gap. Per D-4: `userFills` resends an
      `isSnapshot:true` history on resubscribe (fills recoverable, dedupe by `tid`);
      `orderUpdates`/`userEvents` have no snapshot semantics — order-state gaps are
      real, so the listener treats the 5-min REST reconciler (E8) as load-bearing, not
      a backstop. No WS data for >60s -> stale-price breaker fires (halt pair) via the
      reserved REST budget (E6). Evidence: commit
      `f58b4624e810751d2553f400e4644fd6db417054` (file added alongside secrets runtime)
      + deflake commit `ad14e0a` ("tests: deflake ws stale-price reset via injected
      clock (P3)"); `tests/test_ws_listener.py` — 13 passed. Board: P3-WS (#6, owned by
      market-io).
- [x] **E6 rate-limit budget manager** — `execution/ratelimit.py`: tracks
      requests-spent vs volume-earned quota per (sub)account (HL: 1 req / 1 USDC
      cumulative volume + 10k initial buffer, then 1 req/10s); alerts at 50% burn-rate
      imbalance; reserves the cancel headroom (`min(limit+100k, 2x limit)`) exclusively
      for breaker/deadman actions — normal order flow never touches it; enforces one
      sub-account per strategy (separate limits + isolated margin); market-data pulls
      go through info endpoints on a non-trading path. Evidence: commit
      `3b19d7428774763bd6d9ecb27c9b6db7212d4029` ("execution: rate-limit budget manager
      with reserved cancel headroom (P3)"); `tests/test_ratelimit.py` — 27 passed.
      Board: P3-RLB (#7).

## Deadman + reconciler + event-driven risk

- [x] **E7 scheduleCancel deadman + degraded mode** — `execution/deadman.py`: leg 1,
      HL native `scheduleCancel` scheduled at T+10min and pushed forward every tick
      (process death -> venue cancels all resting orders itself); leg 3, position
      policy — positions <=$500 notional may ride until human intervention, above that
      the degraded-mode loop (breaker priority 3) flattens via reduce-only IOC using
      the reserved cancel budget (E6). (Leg 2, external Healthchecks.io ping, already
      shipped Phase 0 — `tests/test_deadman.py` — 10 passed; this box is legs 1+3
      only, per design line ~3164.) Evidence: commit
      `329432ba968cef3c5e5b0bf7832da397a251767b` ("execution: 3-leg deadman legs 1+3 —
      scheduleCancel push + degraded-mode flatten (P3)"); `tests/test_execution_deadman.py`
      — 20 passed. Board: P3-DM (#8, owned by market-io).
- [x] **E8 position reconciler** — `execution/reconciler.py`: on startup (before any
      trading) and every 5 minutes (risk_snapshot cron), fetches exchange positions +
      open orders, diffs against `capital_allocation`/`orders`; mismatch -> halts new
      orders for affected strategies, writes a `reconciliation_log` row (E1), pages
      operator if `delta_usd` > $50 notional. The Risk Engine reads reconciled state,
      never raw ledger belief. Evidence: commit
      `246081d499d7e703fede4a8cb641912dbc572e1a` ("execution: position reconciler —
      exchange truth vs ledger belief (P3)"), episode lifecycle (supersede/
      auto-resolve/alert-once) added by `31cfd62db3d43aba0cb6fc0294f4085e53d5e5b3`;
      `tests/test_reconciler.py` — 21 passed. Board: P3-REC (#9, owned by recon-risk).
- [x] **E9 event-driven risk wiring** — every WS fill event triggers risk checks (liq
      distance, daily loss, drawdown) synchronously off the event, not just the 5-min
      cron, and updates the `orders` table + paper-live consistency accumulation (§2b
      WS Layer, last bullet). Evidence: `execution/risk_wiring.py`, commit
      `bfa02d8dc13e3a69e5daada7a6b7c343cfde7b94` ("risk: event-driven L2/L3 wiring +
      periodic ops invocation (P3)"), combined ops-cron hook (reconciler +
      liveness in one call) added by `e23344b4e91f93274969e4ad2482323e10c91ba2`;
      `tests/test_risk_wiring.py` — 21 passed,
      `tests/test_reconciler.py::test_run_ops_cron_invokes_both_reconciler_and_liveness`
      included in the 21-passed count above. Board: P3-EDR (#10, owned by recon-risk).

## Paper -> testnet swap

- [ ] **E10 TestnetFillSource** — the Phase-2 `TestnetFillSource` stub (raises
      `NotImplementedError`, `PHASE2_EXIT.md` E8) is implemented behind the same
      `PaperFillSource` seam: places real orders on HL testnet through the order state
      machine (E2/E3) and HL client (E4). Requires an **(OPERATOR)** mainnet
      micro-deposit to unlock the testnet faucet first (D-7 — anti-bot; do this early,
      it blocks any testnet order placement). Board: P3-TFS (#11).
      **Verifier note (P3):** the plumbing is implemented and unit-tested against a
      mocked HL boundary — commit `3fe97b0c4d252f44606b8db6489890422f437658`
      ("paper: TestnetFillSource — real testnet order placement behind the seam
      (P3)"); `tests/test_testnet_fill_source.py` — 17 passed (no real network call,
      per E18). Left **UNCHECKED**: the box's own text requires this to actually
      "place real orders on HL testnet," which cannot be exercised without the
      operator's mainnet micro-deposit unlocking the testnet faucet (D-7) and an
      `HL_AGENT_PRIVATE_KEY` in place. See "Operator actions required" below.

## `kub market add` (flow #6)

- [x] **E11 `kub market add` CLI** — `orchestrator/cli.py`: `kub market add
      DOGE-PERP` downloads candles + funding (reusing `datax/` backfill machinery),
      registers the market in the data catalog + `listings`, and updates the
      researcher prompt's data-inventory block (design line ~3150, flow #6). Evidence:
      commit `521ce85244476a3a6eadf7ef7ea60f6ff5e12868` ("cli: kub market add —
      candles+funding+catalog+listings (P3)"); `tests/test_market_add.py` — 5 passed
      (network mocked, per E18). Board: P3-KMD (#12, owned by recon-risk).

## Sandbox + secrets

- [x] **E12 full process-isolation sandbox** — completes the §2b Sandboxing table on
      top of Phase 2's AST + empty-env layer (`PHASE2_EXIT.md` E4): strategy code runs
      in a **separate OS user** via subprocess, filesystem read-only except a per-run
      scratch dir, **no network egress** from the strategy process (market data passed
      in as arrays, signals out as a result file — the strategy never talks to the
      network). Same sandbox process runs Data Agent ETL scripts (egress whitelisted to
      data hosts only). Property/integration tests: a probe strategy attempting a
      socket connection or a filesystem escape outside scratch is blocked. Evidence:
      commit `921725cd89ea768e44a040ed17b0f402cadcc80b` ("sandbox: process isolation —
      empty env, scratch-only FS, no egress (P3)"); `tests/test_sandbox_process_isolation.py`
      — 11 passed, `tests/test_preflight_sandbox.py` — 65 passed (includes probe-strategy
      socket/escape blocks; some cases darwin-only skipped, see E18). Board: P3-SBX
      (#13, owned by data-sandbox).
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
      **Verifier note (P3):** the code half is implemented and tested — commit
      `f58b4624e810751d2553f400e4644fd6db417054` ("security: secrets runtime,
      HALT-on-unreachable, key-expiry alerts (P3)"); `tests/test_secrets_runtime.py`
      — 13 passed (incl. sandbox-unreachability integration test tied to E12); rotation
      procedure documented at `RUNBOOK.md` §9.16. Left **UNCHECKED**: Doppler account
      provisioning, Tailscale install, and SSH/host hardening are physical operator
      actions on real infra, not verifiable from this worktree. See "Operator actions
      required" below.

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
      **Verifier note (P3):** the monitor is implemented (231 lines, `risk/liveness.py`
      — check_fill_silence/check_position_drift/check_fee_drift) and tested — commit
      `caf231de6657853e50d758b95a2b66316d7169fa` ("risk: economic-liveness alerts —
      silence, drift, fee divergence (P3)"); `tests/test_risk_liveness.py` — 21 passed.
      Left **UNCHECKED**: phone-alert receipt for an induced failure requires a live
      Healthchecks.io-connected phone, unavailable to this verifier. See "Operator
      actions required" below.

## Test hygiene

- [x] **E17 flint test hygiene** — the one known pre-existing flint-serve test failure
      tolerated since Phase 0 (`PHASE0_EXIT.md` era) is made self-sufficient (mocked or
      restructured so it no longer depends on external flint state), so Phase 3's E18
      suite run can require **zero** tolerated failures instead of one. Evidence:
      commits `32c71d85257434dc19ebbfe217ef9cefd760fe98` ("tests: flint bridge test
      manages its server dependency (P3)") and `d27809a2939d15ac3cd87921417d6f2e2f84eb2c`
      ("tests: isolate real_run_tech from ambient flint; repair standalone runner
      (P3)"); `tests/test_flint_bridge.py` — 54 passed under pytest, `python
      tests/test_flint_bridge.py` standalone runner — exits 0 (all PASS/SKIP, zero
      FAIL). Board: P3-TH (#18).

## System invariants (every box, no exceptions)

- [x] **E18 suite + DB discipline** — full `pytest tests/` green with **zero**
      tolerated failures (E17 removes the one Phase 0-2 carried over). `firm/ledger.db`
      and `firm/market_data.db` md5 UNCHANGED by the suite (temp DBs per the house
      fixture pattern). **No live network calls in tests** — the HL SDK client, WS
      connections, and any exchange HTTP boundary are mocked; **no test ever places a
      real exchange order**, testnet included (E10's real-testnet path is exercised
      outside pytest, e.g. a manual/CI-gated script, never inside the suite). Hermetic
      agent sessions preserved for the Data Agent (`setting_sources=[]`, `tools=[]`).
      `ANTHROPIC_API_KEY` never touched; `KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST` never
      set. Board: P3-VERIFY (#19), blocked by E1-E17.
      **Verifier evidence (P3, run by p3-verifier2 on branch
      `worktree-agent-ad1b9729c52dd678f`, merged to main tip `0ba9a96` incl.
      `9aba912`):** `/opt/homebrew/bin/python3.11 -m pytest tests/ -q` →
      **1186 passed, 2 skipped, 0 failed** (289.9s). The 2 skips are
      environment-conditional, not tolerated failures: `tests/test_gauntlet_engine.py:633`
      and `tests/test_paper_engine.py:498` both skip because `firm/market_data.db` is
      absent in this worktree (a real-market-data-dependent case, guarded by
      `@pytest.mark.skipif`) — unrelated to E17's flint-serve failure class, which is
      confirmed gone (zero FAIL). DB discipline: this worktree carries no
      `firm/ledger.db` or `firm/market_data.db` at all (fresh worktree, no prod files
      present to hash/diff); `git status --short` clean before and after the run,
      confirming the suite created/wrote nothing into the tracked tree. This worktree
      also has no `firm/HALT` — per the task brief this is expected and the suite is
      HALT-independent since `9aba912`. `python smoke_test.py` (run against its
      default throwaway temp ledger, `firm/ledger.db` untouched) — passed
      ("Smoke test passed."). `python tests/test_flint_bridge.py` standalone
      runner — exit 0. `KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST` was never set;
      `ANTHROPIC_API_KEY` was never touched.
- [x] **E19 fresh-eyes adversarial review** — independent reviewer agents over: order
      state machine race conditions (crash between persist/send/ack — E2/E3), reconciler
      false-negatives and the halt-on-mismatch path (E8), full process-isolation
      sandbox escape (E12 — not just the AST layer), secrets unreachability from the
      sandboxed Data Agent runner and the strategy process (E12/E13), rate-limit budget
      exhaustion handling (E6), each deadman leg's failure mode independently (E7).
      Every real finding bug-looped (RED->GREEN) to zero. Board: P3-VERIFY (#19).
      **Verifier evidence (P3, re-checked after merge to main tip `3568a3e`):** the
      "## Review gate (2026-07-02)" section below documents the Opus fresh-eyes
      review — 6 findings (2 HIGH, 3 MED, 1 LOW), each with a fix commit; all four
      fix hashes verified present in `git log`:
      `f271f21` (#28 HIGH, idempotent fill application via `applied_fills` ledger +
      migration 15), `96efea4` (#29 HIGH, `place_order` enforces strategy pause),
      `4b86e30` (#30 MED, deadman heartbeat off the emergency reserve), `dfd689a`
      (#31a/b/c, fail-loud exchange reads + atomic budget writes + loud expiry skip).
      Spot-run scoped proof: `tests/test_risk_wiring.py` — 22 passed, including the
      #28 HIGH replay-idempotency test
      `test_on_fill_replay_of_applied_tid_is_idempotent_across_restart`. Six
      additional lenses examined-and-cleared are listed in the review-gate section.
- [ ] **E20 commit + roadmap** — clean commit series tagged `(P3)`; tracked tree
      clean; `python scripts/progress.py` regenerated (`docs/ROADMAP.md` shows P3 done)
      and `python scripts/progress.py --check` exits 0. Board: P3-VERIFY (#19).
      **Verifier note (P3):** `git status --short` clean; `python scripts/progress.py
      --check` exits 0 (ROADMAP.md is internally consistent with checked boxes at time
      of check). But `docs/ROADMAP.md` still shows P3 as `in progress` (not done) —
      correctly so, since E10/E13/E16 (OPERATOR) and E20 itself remain open. Per
      this doc's own definition ("Phase 3 is DONE when every box below is checked"),
      E20 cannot be true until those close. Not evidenced as complete — see
      "Verification failures" below. (Per this verifier's brief, `docs/ROADMAP.md`
      regeneration is lead-only and was not run.)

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

## Operator actions required

Boxes below cannot be closed by an autonomous agent — they need Sohan (or whoever
holds the venue/infra accounts) to act on real infrastructure/accounts. Each line
is one concrete action and the box it unlocks.

- **Mainnet micro-deposit -> testnet faucet -> `HL_AGENT_PRIVATE_KEY`** — deposit a
  small amount to the Hyperliquid mainnet address to pass HL's anti-bot gate (D-7),
  claim testnet funds from the faucet, mint an agent key via `HLClient.approve_agent()`
  (`RUNBOOK.md` §9.16), and place it in Doppler/`firm/.env.secrets` as
  `HL_AGENT_PRIVATE_KEY`. Unlocks: **E10** (TestnetFillSource live-testnet order
  placement smoke test — the code/tests are already green against a mock; this is
  the one remaining real-testnet exercise, run outside pytest per E18).
- **Doppler account provisioning** — create the Doppler project/config for
  kubera's secrets, wire `doppler run -- python -m orchestrator...` into the
  process launch. Unlocks: half of **E13** (the runtime code + tests are already
  green; this closes the "Doppler unreachable -> HALT + page" path against a real
  Doppler account instead of the local `firm/.env.secrets` fallback).
- **Tailscale installed on the droplet** — install and join Tailscale on the
  production host so SSH is reachable only over the Tailscale network (part of the
  §2b host-hardening table: ufw default-deny inbound except SSH+Tailscale).
  Unlocks: the other half of **E13** (host hardening).
- **SSH hardening on the actual host** — key-only auth, no root login, ufw
  default-deny inbound, fail2ban, unattended-upgrades, applied to the real
  production droplet (not verifiable from a dev worktree). Unlocks: the remainder
  of **E13**.
- **Phone-alert verification for an induced economic-liveness failure** — induce
  one real failure (e.g. stop fills for a live strategy past the silence
  threshold) and confirm the Healthchecks.io fail-ping actually reaches a phone,
  same pattern as Phase 0's deadman fail-alert verification. Unlocks: **E16**
  (the monitor code + tests are already green; this is the human-in-the-loop
  confirmation that paging actually reaches a person).

## Verification failures

- ~~E19~~ **RESOLVED (2026-07-02, second pass):** initially listed here for lack of
  evidence; the review gate has since landed (see "## Review gate (2026-07-02)"
  below and E19's inline evidence — fix commits `f271f21`/`96efea4`/`4b86e30`/
  `dfd689a` all verified in `git log`, scoped spot-run green). E19 is now ticked.
- **E20 commit + roadmap** — not evidenced as complete. `git status --short` is
  clean and `python scripts/progress.py --check` exits 0, but `docs/ROADMAP.md`
  still shows Phase 3 as `in progress`, which is correct given E10/E13/E16
  (OPERATOR-gated) remain open. E20 can only close after those do; this verifier
  did not regenerate `docs/ROADMAP.md` per its brief (lead-only).

## Review gate (2026-07-02)

Opus fresh-eyes adversarial review of the Phase 3 execution layer (E19
surfaces). Findings, each fixed RED-first per the CLAUDE.md bug loop:

- **#28 HIGH** — `execution/risk_wiring.py` — additive WS fill application vs
  the resolver's absolute REST write double-counted replayed fills across a
  restart (partial->filled fired early, remainder rested unmanaged) — fixed
  in `f271f21` (migration 15 `applied_fills` ledger; fills derived, not
  accumulated).
- **#29 HIGH** — `execution/order_machine.py` — `place_order` never read
  `strategies.stage`, leaving the reconciler drift-halt advisory at the
  chokepoint — fixed in `96efea4` (`StrategyPaused` raised before intent
  persistence; `emergency=True` reduce-only exemption for the deadman).
- **#30 MED** — `execution/deadman.py` — leg-1 scheduleCancel heartbeat
  charged the monotonic emergency cancel reserve every tick, exhausting it
  in ~a week and killing legs 1 and 3 together — fixed in `4b86e30`
  (push-near-expiry cadence + dedicated ratelimit heartbeat allocation;
  reserve now exclusively for breaker/flatten/emergency).
- **#31a MED** — `execution/reconciler.py` — `get_reconciled_positions` read
  a malformed/keyless `user_state` payload as `{}` = flat, blinding the Risk
  Engine — fixed in `dfd689a` (`ExchangeStateUnreadable`; empty list stays
  valid flat; reconcile paths keep their fail-safe lenient `{}`).
- **#31b MED** — `execution/ratelimit.py` — `RateLimitManager`'s
  load->mutate->save could interleave with a concurrent writer and silently
  lose a spend — fixed in `dfd689a` (BEGIN IMMEDIATE around every
  read-modify-write).
- **#31c LOW** — `orchestrator/secrets.py` — `check-expiry` with
  `HL_AGENT_KEY_EXPIRES_AT` unset exited 0 silently, looking alive while
  checking nothing — fixed in `dfd689a` (warning-level alert via the
  existing path; still exit 0).

Lenses examined and cleared (verified sound, no fix needed): double-order
paths (idempotent cloid replay + persist-before-send), position sign math
(long/short, buy/sell netting), cloid consistency (PK vs wire truncation),
reserve isolation (normal spend structurally unable to reach the cancel
reserve), durable breakers (circuit_breaker_log row + events publish in one
transaction), and mainnet refusal (TestnetFillSource rejects any non-testnet
base_url outright).
