# Kubera Architecture — Final

**Last revised:** 2026-04-21, after consultant audit (see [`00-AUDIT.md`](./00-AUDIT.md)).
**Status:** This is the reference architecture. Current code implements an earlier shape; see [`05-migration.md`](./05-migration.md) for the transition.

---

## One-paragraph summary

Kubera is a single autonomous trading system run by one human operator. It organizes its work into **desks** — one per trading platform. A **Flint desk** (crypto perps) is live now. A **QuantConnect desk** and others are deferred until the Flint desk is proven. Each desk runs a minimal team of four role types: **researcher** (writes hypotheses and Flint Strategy code directly — no template layer), **reviewer** (judges hypothesis rigor and code faithfulness in one pass), **ops** (watches data, paper sessions, live strategies, runs daily drift + weekly attribution scripts), and **CIO** (human; signs off on live capital, sets policy). Decisions that are numeric — risk limits, auto-promotion, reconciliation drift, attribution — are deterministic Python, not Claude sessions. Claude is used only where judgment is the product.

---

## How to read this directory

Read in this order. Each doc is short enough to finish in one sitting.

| # | File | What it covers |
|---|------|----------------|
| 0 | [`00-AUDIT.md`](./00-AUDIT.md) | The consultant audit of the prior draft. Kept as record of why the architecture is shaped the way it is. |
| 1 | [`01-principles.md`](./01-principles.md) | Six principles and the invariants we refuse to break. |
| 2 | [`02-structure.md`](./02-structure.md) | The desk model + four agent role cards. One page per role. |
| 3 | [`03-pipeline.md`](./03-pipeline.md) | The stage machine from idea to `live_real`, handoff contracts, kill switches, human-in-the-loop. |
| 4 | [`04-ledger.md`](./04-ledger.md) | Schema and the interfaces between agents and Python subsystems. |
| 5 | [`05-migration.md`](./05-migration.md) | Phase A (4 steps, ~1 week — the urgent direct-code cutover) and Phase B (gradual, as the system matures). |
| 6 | [`06-open-questions.md`](./06-open-questions.md) | Things deliberately unresolved. Brief. |
| — | [`archive/`](./archive/) | The original 10-file draft, superseded. Kept for history; not normative. |

---

## The picture

```
                        ┌───────────────────────────────┐
                        │         KUBERA                │
                        │                               │
                        │  scheduler · ledger · HALT    │
                        │  CIO dashboard · kill switches│
                        └──────────────┬────────────────┘
                                       │
                                       │  CIO (human): live_real signoff,
                                       │               policy, capital caps
                                       │
                ┌──────────────────────┴─────────────────────┐
                │                                            │
      ┌─────────▼─────────┐                        ┌─────────▼─────────┐
      │   FLINT DESK      │                        │   QC DESK         │
      │   (crypto perps)  │                        │   (US equities)   │
      │   — live          │                        │   — future        │
      ├───────────────────┤                        ├───────────────────┤
      │ researcher × 2-3  │                        │ (same shape)      │
      │ reviewer                                   │                   │
      │ ops                                        │                   │
      ├───────────────────┤                        │                   │
      │ Python (not agents):                       │                   │
      │  · risk.py        │                        │                   │
      │  · reconciler.py  │                        │                   │
      │  · attributor.py  │                        │                   │
      │  · auto_promoter  │                        │                   │
      └───────────────────┘                        └───────────────────┘
```

- **Three agent roles per desk** — researcher (N), reviewer (1), ops (1). Plus CIO (human, shared across desks).
- **All the "it's numeric, not judgment" work is Python**, not Claude: risk enforcement, reconciliation, attribution, auto-promotion.
- **Desks are DB-separated**, not column-separated. `firm/flint/ledger.db` + (future) `firm/qc/ledger.db`. No `platform` column on any table.
- **Templates are deleted.** Researchers submit `strategy.py` directly. Bridge becomes a thin read/execute layer.

---

## What this plan rejects, and why

In contrast with the original 10-file draft:

- **No `holding company` vocabulary.** Kubera is one system. Desks are desks.
- **No 9-11 agent roster per desk.** 3 agents + CIO. The other supposed "roles" (feature, qt, risk, infra, reconciler, attributor) were either premature specializations of a single reviewer, or numeric scripts that don't need a Claude session at all.
- **No `platform` column migration across 9 tables.** One desk = one DB file. When a second desk arrives, copy and fork.
- **No 12-step migration over 6-8 weeks.** Four steps over a week for the urgent cutover; the rest is optional polish.
- **No attribution/reconciliation/risk as Claude sessions.** Pandas is free; Claude tokens aren't.

See [`00-AUDIT.md`](./00-AUDIT.md) for the full rationale, finding by finding.

---

## What this plan keeps from the original

- Direct-code submission replaces the template classifier. This is the key win.
- CIO-gated `live_pending_signoff → live_real`. Core safety invariant.
- Append-only ledger as single source of truth.
- Stage machine (submitted → under_review → approved → backtested → paper → live_sim → pending → live_real → paused/killed).
- Dama's useful taxonomy — research/dev/ops split, strategy types, signal categories — as intellectual framing, not literal org chart.
- The Phase 3 goal: ≥1 strategy with OOS Sharpe ≥ 1.0 that survives the full pipeline.

---

## If you only read one doc

Read [`02-structure.md`](./02-structure.md). The role cards tell you who does what. If you're about to code, read [`05-migration.md`](./05-migration.md) Phase A.
