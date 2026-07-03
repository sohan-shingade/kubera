# Kubera v2 — Roadmap

Phased build of the autonomous quant firm. **Intent** (phase goals) is hand-written in `scripts/progress.py`; **status** is generated below from exit-criteria docs + git + tests — never hand-ticked.

Full design: `KUBERA_V2_DESIGN.md` §12. Per-phase acceptance: `docs/PHASE{n}_EXIT.md`.

Tracking/regen commits must NOT carry a phase tag like `(P3)` — the commit counter matches every tagged subject, so a tagged regen commit immediately re-stales the ROADMAP it regenerated (see `scripts/progress.py::commit_count`).

## Phase intent

- **P0 Foundation** — Billing/deadman/WAL/migrations, Agent SDK boundary, coordination, spans+spend breaker, seeds, market-data backfill.
- **P1 Gauntlet + Risk** — Cost-model backtest engine, tiered statistical gauntlet (DSR), risk monitors/breakers/sizing/allocator, operator CLI, v1 calibration.
- **P2 Research Loop Live (paper)** — Researcher prompt v2 + pre-flight + AST sandbox, Code Reviewer agent w/ seeded-bug bench, HL testnet paper trading, variation, analyst.
- **P3 Execution Layer** — Order state machine + cloids, position reconciler, WS risk listener, rate-limit budget, scheduleCancel deadman, full sandbox, data agent.
- **P4 Learn + Registry** — Contrastive lesson extraction, factor registry, yield tracking, consolidation.
- **P5 Live Capital** — Pre-launch checklist green; first human-signed live strategy.
<!-- BEGIN GENERATED: scripts/progress.py — do not edit by hand -->

## Status (derived — regenerate with `python scripts/progress.py`)

Total tests collected: **1222**

| Phase | Title | Status | Exit criteria | Commits | Proof |
| ----- | ----- | ------ | ------------- | ------- | ----- |
| P0 | Foundation | ✅ done | 11/11 | 4 | `docs/PHASE0_EXIT.md` |
| P1 | Gauntlet + Risk | ✅ done | 15/15 | 5 | `docs/PHASE1_EXIT.md` |
| P2 | Research Loop Live (paper) | ✅ done | 15/15 | 1 | `docs/PHASE2_EXIT.md` |
| P3 | Execution Layer | 🔨 in progress | 16/20 | 33 | `docs/PHASE3_EXIT.md` |
| P4 | Learn + Registry | ⬜ planned | — | 0 | — |
| P5 | Live Capital | ⬜ planned | — | 0 | — |

Status is computed, not typed: `done` requires every exit-criteria box checked in the phase's `PHASE{n}_EXIT.md`. A box is checked only when its evidence (test, commit, run) exists. See `scripts/progress.py`.

<!-- END GENERATED -->
