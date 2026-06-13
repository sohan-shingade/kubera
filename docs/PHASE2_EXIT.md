# Phase 2 Exit Criteria — Research Loop Live (paper)

Source of truth: `KUBERA_V2_DESIGN.md` §3 (Research Layer — prompt v2, scheduler, variation,
experience store, factor registry, novelty), §3b (Research Quality Loop — pre-flight Fix 1,
gauntlet feedback Fix 2, calibration Fix 3, near-miss auto-variation Fix 6, learning Fix 7),
§2b Strategy Code Sandboxing + Secrets, §4 (Code Review, Strategy Lifecycle 2-stage ramp,
Paper Trading, Launch Modes, Paper-to-Live Consistency, Capital Allocator), §6 (Learn Module
— lesson extraction, decay, K=5×3 retrieval), §12 phase plan p2a–p2f; `KUBERA_V2_IMPL_PLAN.md`
deltas D-7 (testnet faucet needs mainnet deposit). Canonical gauntlet pass rule (§3b Fix 5):
mandatory 5/5 AND quality ≥2/3; classification garbage/weak/near_miss/pass per the §3b table.

**Scope decision (2026-06-13, Sohan):** paper trading is built as a **deterministic
forward-sim** (real `firm/market_data.db` + the Phase-1 cost+funding model) behind a
`PaperFillSource` seam. Real HL testnet order placement is deferred to **Phase 3** (it needs
the order state machine + reconciler AND an operator mainnet deposit to unlock the testnet
faucet — D-7 — neither autonomous). `TestnetFillSource` is a Phase-3 stub. The loop runs
end-to-end on paper NOW; Phase 3 swaps the fill source with no loop rewrite. The sim buffer
the design deleted is reintroduced **honestly labeled as sim, never faked as testnet**.

Phase 2 is DONE when every box below is checked, with evidence.

## Researcher prompt v2 + dynamic context (`prompts/`, `research/`)

- [x] **E1 researcher_v2 static prompt** — `prompts/researcher_v2.md`: v1 (`researcher_flint.md`)
      structure kept (exact data inventory w/ row counts, "read flint docs first",
      pre-registration, bridge self-check, hard rotation rules, non-negotiables, "when NOT to
      submit", real failure examples), adapted for SDK typed tools (calls `submit_strategy`,
      not raw SQL/CLI) + capacity-aware design block ($1.5–2.5k floor, low turnover) + gauntlet
      anti-patterns table. Active version recorded `launch_config('researcher_prompt_version','v2')`.
- [x] **E2 dynamic context assembly** — `research/context.py build_dynamic_context(conn, mode, ...)`
      assembles the per-call user message: mode section (new/variation/combination), gauntlet
      calibration block, retrieved lessons (K=5 × 3 layers), forbidden directions (top by
      relevance), factor-registry summary, regime + Fear&Greed snapshot, capital constraints,
      mode-specific context. `research/calibration.py build_calibration_context(conn)` — recent
      pass-rate/failure-mode/near-miss summary from `gauntlet_results` (last 30d), exactly the
      §3b Fix 3 queries. Deterministic, table-driven (no hardcoded numbers); fixture tests assert
      assembled blocks match seeded rows.
- [x] **E3 research scheduler (mode selection)** — `research/scheduler.py`: weighted round-robin
      over `research_allocation` (seed new 0.5 / variation 0.35 / combination 0.15, 0.1 floor per
      mode so none starves). Weights recomputed by OPERATOR monthly, never auto (M17). Variation
      mode only selected when the variation queue is non-empty. Each weight change → an
      `allocation_updated` event. Deterministic given a seed; tested.

## Pre-flight + AST sandbox + submit tool (`research/`, `orchestrator/agent_tools.py`)

- [x] **E4 pre-flight + AST sandbox** — `research/preflight.py`: six checks (§3b Fix 1), all in
      <1s budget — compiles+runs, signal non-constant, signal range finite (no NaN/inf/unbounded),
      reads only catalog tables, preliminary Sharpe > 0.3 (quick backtest), no forbidden-direction
      match (exact theme/market + keyword overlap vs `forbidden_directions`; embeddings deferred D5).
      `research/sandbox.py`: static AST denylist (reject import/call of `os`, `sys`, `socket`,
      `subprocess`, `ctypes`, `importlib`, `eval`, `exec`, and `open` outside the scratch dir) +
      subprocess execution with **empty env + whitelisted vars only** (strategy process cannot read
      the wallet key). Property tests: each denylisted construct is rejected; a probe strategy that
      tries to read a secret env var sees nothing. (Full process isolation — separate OS user, RO fs,
      network-egress block — is Phase 3 p3f; Phase 2 ships the AST layer + empty-env subprocess.)
- [x] **E5 submit_strategy typed tool** — `research/submit.py` + thin `orchestrator/agent_tools.py`
      wrapper: pre-flight runs **synchronously inside the tool turn**; a failure returns a structured
      tool result `{"preflight":"failed","check":...,"detail":...}` so the researcher fixes and
      resubmits within the same session; **max 2 resubmits/session** then the session ends and the
      failure is logged. Embeds `schemas/strategy.schema.json` verbatim (one source of truth).
      `preflight_failures` counted per session (span / `system_metrics`). Hermetic invariant
      preserved (`setting_sources=[]`, `tools=[]`).

## Code Reviewer + seeded-bug benchmark (`research/`, `tests/`)

- [x] **E6 code reviewer** — `research/code_review.py` + `prompts/code_reviewer_v1.md`: LLM **code**
      review (not market review), runs ONLY on gauntlet survivors. Six checks (§4): look-ahead bias,
      survivorship (cross-ref `listings` PIT), implementation↔hypothesis match, data snooping,
      data-dependency audit (cross-ref catalog `quality_notes` — Pyth volume = auto-fail),
      execution-safety checklist (bounded sizes, reduce-only where claimed, no state mutated outside
      signal output, turnover consistent w/ execution_style, handles missing data w/o crashing).
      Verdict structured; failures route to Learn. `launch_config('code_reviewer_prompt_version','v1')`.
- [x] **E7 seeded-bug bench** — `tests/bench_seeded/`: 10 strategies with KNOWN injected
      look-ahead/leakage/snooping bugs + harness that runs the reviewer logic and scores detection
      rate, written to `system_metrics`. Acceptance: detection ≥ **8/10**; below 8/10 blocks the next
      live promotion (gate documented). Deterministic test (the *detector* logic is tested
      deterministically; any LLM call in the live path is mocked in tests — never a real claude call).

## Paper trading (forward-sim) (`paper/`)

- [x] **E8 paper engine + seam** — `paper/engine.py`: `PaperFillSource` ABC; `SimFillSource`
      forward-simulates fills against real `firm/market_data.db` using the Phase-1 cost+funding model
      (`gauntlet/costs.py`, `gauntlet/engine.py` reused — NO duplicated cost math); `TestnetFillSource`
      is a Phase-3 stub raising `NotImplementedError`. Tick loop: signal → fills (paying
      `fee_schedule` for declared execution_style, hourly funding from the live feed) → positions →
      equity/PnL, persisted to paper tables. Tracks the §4 ramp gate (**30 days AND 30+ trades**,
      paper Sharpe > 0.8 → signoff-eligible — NOT auto-promoted; human gate). Computes the
      paper-to-live consistency check (slippage ≤2× model, fill-rate >95%, funding drag ≤1%, latency
      ≤5s — in sim these are trivially satisfied but the computation + thresholds exist for Phase 3).
      Feeds Risk Engine L2 monitors (rolling Sharpe 30/60/90d, drawdown HWM, funding P&L). Outputs
      reconcile with `gauntlet/engine.py` on a shared fixture to 1e-9 (same cost model, no drift).

## Variation / combination + Learn loop (`research/`, `learn/`)

- [x] **E9 variation/combination** — `research/variation.py`: near-miss auto-variation pipeline —
      classify the failing test → emit a targeted variation task (cost→reduce turnover, regime→add
      filter, stationarity→use returns, PF→tighten entry/stop), enqueue. Mutation budget: **max 5
      variations per source factor** → "fully explored"; `source_factor_id` links variations to parent;
      parameter-only changes are explicitly NOT LLM tasks (note → Optuna, out of scope here).
      Combination mode: pick 2+ factors with pairwise corr < 0.3, build the Mode-C task. Variation
      mode is gated on queue depth (feeds E3).
- [x] **E10 analyst lesson loop** — `learn/lessons.py` + `learn/analyst.py`: extract structured
      lessons from outcomes (gauntlet_rejection / code_review_failure / paper_failure) into the
      `lessons` table (observation/hypothesis/prescription/conditions; `half_life_days` set from
      `lesson_type` per the §6 decay table — NO default 90; importance starts 2.0, live 5.0;
      decay `temporal_score = exp(-ln2 · days/half_life)`). K=5 × 3-layer retrieval is **plain SQL**
      (filter by type+condition, rank `importance DESC, temporal_score DESC`) — this is what E2 injects.
      Populate `forbidden_directions` from garbage outcomes. Record every outcome in
      `strategy_outcomes`. (Contrastive ExpeL extraction + consolidation + `yield_metrics` weekly
      review are Phase 4; Phase 2 ships extract → store → inject, which closes the compounding loop.)

## Schema + wiring + operator

- [x] **E11 migration 10** — tables (idempotent, numbered, tested like 1–9): `research_allocation`,
      `experience_store`, `forbidden_directions`, `factor_registry`, `factor_correlations`, `lessons`,
      `strategy_outcomes`, `strategy_health`, `yield_metrics`, `launch_config`, `gauntlet_calibration`,
      and paper tables (`paper_positions`, `paper_equity`; reuse/extend the existing `paper_fills`
      from migration 1 rather than shadowing it). `system_metrics` created if absent. No destructive
      ALTERs; column-existence guards. `capital_allocation` already has the full §4 launch column set
      (migration 9) — do NOT recreate it.
- [x] **E12 scheduler pipeline + CLI** — `orchestrator/scheduler.py`: wire the loop
      researcher → (in-tool pre-flight) → gauntlet → code_review → paper, dispatching researcher
      sessions by `research_allocation` weight; **mock-mode testable end-to-end with zero live claude
      calls**. CLI (`orchestrator/cli.py`, plain argparse): `kub research weights`,
      `kub paper status`, `kub strategy signoff <id>` (paper→live, the HUMAN gate — records
      `signoff_by`, refuses if not paper-eligible), `kub lessons [--type]`. Every action logged as an event.

## System invariants (every box, no exceptions)

- [x] **E13 suite + DB discipline** — full `pytest tests/` green: no new failures (1 known
      pre-existing flint failure tolerated). `firm/ledger.db` and `firm/market_data.db` md5 UNCHANGED
      by the suite (tests use temp DBs; `market_data.db` `mode=ro` allowed). Hermetic agent sessions
      (`setting_sources=[]`, `tools=[]`). `ANTHROPIC_API_KEY` never touched; `KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST`
      never set. No real claude call in any test (LLM paths mocked at the SDK boundary).
- [x] **E14 fresh-eyes adversarial review** — independent reviewer agents over: look-ahead/leakage in
      the paper engine + code-reviewer detector, AST sandbox escape + secret reachability,
      prompt-injection on the `submit_strategy` tool surface, paper-to-live + allocator invariants,
      Learn retrieval ranking/decay correctness. Every real finding bug-looped (RED→GREEN) to zero.
- [x] **E15 commit + roadmap** — clean commit series tagged `(P2)`; tracked tree clean;
      `python scripts/progress.py` regenerated (`docs/ROADMAP.md` shows P2 done) and
      `python scripts/progress.py --check` exits 0.

## Discipline (binding on every build agent)

- RED-first per CLAUDE.md bug loop; new code lands with failing-test-first evidence.
- python3.11 (`/opt/homebrew/bin/python3.11`); tests use temp DBs, NEVER `firm/ledger.db`.
- Never set `KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST`. Never touch `ANTHROPIC_API_KEY`.
- Claude Agent SDK only for any LLM call (never raw anthropic SDK — bills API not Max credit).
- Thresholds/fees/weights come from tables (`risk_limits`, `fee_schedule`, `research_allocation`,
  `launch_config`), not constants. Prompts are git-tracked, versioned, active version in `launch_config`.
- Surgical changes (Karpathy rules); new code in `research/`, `paper/`, `learn/`, `prompts/`;
  v1 modules adapted in place.
