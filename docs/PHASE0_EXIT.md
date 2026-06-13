# Phase 0 Exit Criteria — Foundation (retroactive)

Written 2026-06-13 to give Phase 0 the same derived-status treatment as later
phases. Every box was verified at build time (2026-06-11/12); evidence is the
committed code + tests + the verification run recorded in
`KUBERA_V2_AUDIT.md` / memory. Commits tagged `(P0...)`: `051f1cd`, `916ec9c`,
`acc5f13`, `89e648a`, `d0a55d2`.

- [x] **P0.0 billing** — verified Agent SDK draws the Max credit pool, not an
      API key; `ANTHROPIC_API_KEY` hard-fail + scrub in `orchestrator/agent_runtime.py`;
      console showed zero API usage. (`scripts/verify_billing.py`)
- [x] **P0.1 Agent SDK boundary** — single wrapper `run_agent_session`, hermetic
      sessions (`setting_sources=[]`, `tools=[]`), PreToolUse deny-firewall, typed
      `submit_signal` tool embedding `schemas/signal.schema.json`. (`tests/test_agent_runtime.py`,
      `test_agent_tools.py`)
- [x] **P0.2 coordination** — honker==0.2.6 module (flag-gated, default polling),
      transactional enqueue/ack-after-commit, scheduler wiring. (`tests/test_coordination.py`,
      `test_scheduler_coordination.py`)
- [x] **P0.3 WAL connection factory** — `_connect()` WAL + busy_timeout + FK on,
      call-time `LEDGER_PATH` resolution. (`tests/test_ledger_wal_migrations.py`)
- [x] **P0.4 numbered migrations** — runner + `schema_version`, migrations 1–8,
      idempotent. (`tests/test_ledger_wal_migrations.py`)
- [x] **P0.5 deadman + alerts** — Healthchecks ping (env-gated, soft-fail), alert
      channels; fail-alert fired and verified. (`tests/test_deadman.py`)
- [x] **P0.6 spans + spend breaker** — trace/span hierarchy, spend breaker trips at
      >$15/day or >25 sessions/day → HALT + page. (`tests/test_spans.py`,
      `test_spend_breaker.py`)
- [x] **P0.7 seeds** — `fee_schedule` (HL 4.5/1.5 bps) + 14 `risk_limits` rows, each
      cited to design §2; INSERT OR IGNORE. (`tests/test_seeds.py`)
- [x] **P0.8 market-data backfill** — `datax/` over 50 perps: 1h candles
      (2025-07-31→present via HL API + Reservoir S3 resample) + 365d funding; QA exit 0
      with calibrated gap rule; `firm/market_data.db`. (`tests/test_datax.py`)
- [x] **P0.9 smoke-test safety** — `smoke_test.py` safe-by-default, prod ledger
      refused with no override, backup-before-wipe. (`tests/test_smoke_test_safety.py`)
- [x] **P0.10 real e2e** — researcher session → typed tool → validators → ledger
      (`sig_btcfndrev001` under_review) → span with $0.26 cost.
