# Phase 1 Exit Criteria — Gauntlet + Risk

Source of truth: `KUBERA_V2_DESIGN.md` §2 (Risk Engine, lines ~997-1196), §3b Fix 2/Fix 5
(gauntlet_results schema + classification, lines ~1773-1900), §4 (Statistical Gauntlet +
Backtest Cost Model + Tiered Tests + Capital Allocator, lines ~2049-2290), §12 phase plan;
`KUBERA_V2_IMPL_PLAN.md` deltas D-6 (post-cutoff OOS weighting), stack pins.

Phase 1 is DONE when every box below is checked, with evidence.

## Gauntlet core (`gauntlet/`)

- [x] **E1 engine** — `gauntlet/engine.py`: vectorized hourly backtest over positions
      (DataFrame time×coin, signed target weights) and 1h candles from `firm/market_data.db`.
      Costs per fill: `fee + half_spread + impact`; fee read from `fee_schedule` table by
      declared `execution_style` (maker/taker/mixed); funding applied as hourly signed cash
      flow at settlement boundaries from the funding table. Outputs: net returns series,
      equity curve, trade stats, `annualized_cost_drag` (first-class). No blanket bps anywhere.
      **Oracle test**: results match an independent naive loop-based reference implementation
      (in-test) to 1e-9 gross / 1e-9 net on synthetic fixtures; vectorbt cross-check if its
      API cooperates (skip-with-reason allowed for vectorbt only, never for the naive oracle).
- [x] **E2 splits** — `gauntlet/splits.py`: purged walk-forward, K=3, embargo. Tests prove
      train/test never overlap and embargo rows are excluded.
- [x] **E3 dsr** — `gauntlet/dsr.py`: PSR + Deflated Sharpe (Bailey & López de Prado closed
      forms, skew/kurtosis-adjusted). Trial count N = firm-wide cumulative count from
      `gauntlet_trials` (every backtest/gauntlet run ever logged). Unit tests against
      hand-computed / published reference values.
- [x] **E4 mc** — `gauntlet/mc.py`: (a) permutation test, 1000 shuffles, p<0.05;
      (b) `arch.bootstrap.StationaryBootstrap` block bootstrap CI. Seeded, deterministic tests.
- [x] **E5 gates** — `gauntlet/gates.py`: pre-gate book-corr >0.4 hard reject; mandatory tier
      5/5 (OOS Sharpe >0.8/fold net, MC p<0.05, maxDD <20%, profitable at 3x costs, DSR p<0.05);
      quality tier 2/3 (PF >1.5, vol-tercile regimes ≥2/3, ADF+KPSS stationarity); bonus
      complexity flag (AST <120). Classification EXACTLY per canonical table:
      garbage / weak / near_miss (4/5 margin >-0.15 OR 5/5+quality<2) / pass.
      Writes full `gauntlet_results` scorecard row (per-test value+pass+margin, nearest_miss,
      annualized_cost_drag). D-6: OOS windows weighted to post-authoring-model-cutoff data;
      `model_cutoff` recorded per strategy.

## Schema

- [x] **E6 migration 9** — tables: `gauntlet_results` (full §3b Fix 2 column set),
      `gauntlet_trials`, `risk_snapshots`, `drawdown_tracker`, `circuit_breaker_log`,
      `capital_allocation`. Idempotent, numbered, tested like migrations 1-8.

## Risk engine (`risk/`) — all math, zero LLM

- [x] **E7 monitors** — `risk/monitors.py`: portfolio CVaR (99% 1-day ES, historical sim,
      exponentially weighted + forced stressed windows), per-strategy drawdown tracker (HWM),
      rolling Sharpe 30/60/90d, funding-exposure monitor (> -2% NAV/month → pause),
      data staleness. Thresholds read from seeded `risk_limits` (never hardcoded).
      Writes `risk_snapshots`.
- [x] **E8 breakers** — `risk/breakers.py`: 8 breakers with priority composition (highest
      priority wins on co-fire; contradictory lower actions recorded not executed), explicit
      recovery conditions per design table, `circuit_breaker_log` rows, degraded-mode state.
      Actions in Phase 1 = deterministic state changes + alerts (no live orders yet).
- [x] **E9 sizing** — `risk/sizing.py`: vol targeting (`target_vol/realized_vol*alloc`),
      `round_to_executable` (venue size_step, $10 min notional), drift accumulator that
      rebalances when drift > max($10, 0.5% of book). Property tests: never emits sub-$10
      deltas, never breaches size_step grid.
- [x] **E10 allocator** — `risk/allocator.py`: invariants Σ target_pct ≤ 100% AND projected
      margin util < 60% (property-tested); deferred queue when book full; funding floor
      max(strategy.min_capital_usd, $1,500); rebalance on retire/demote (top up under-target
      by yield rank, then best deferred); every decision an event row.

## Operator + calibration

- [x] **E11 CLI** — `kub strategy pause|reduce|retire <id>`, `kub allocation adjust <id> <pct>`,
      `kub gauntlet threshold <test> <value>`, `kub halt|resume`. All actions logged as events.
      Plain argparse (SSH-from-phone friendly).
- [x] **E12 retroactive v1 calibration** — every recovered v1 strategy run through the new
      gauntlet against real `firm/market_data.db`; report at
      `firm/research/gauntlet_calibration_v1.md` with per-strategy scorecards +
      threshold-review summary (would thresholds have passed/blocked what v1 promoted?).
      Sanctioned prod writes for this script (exactly, no others):
      (1) `gauntlet_results` — one INSERT OR REPLACE row per reconstructable strategy;
      (2) `gauntlet_trials` — one INSERT row per reconstructable strategy (counted for DSR N);
      (3) `schema_version` + migration 9 tables if ledger is behind v9;
      (4) `risk_limits` — 8 idempotent `gauntlet_*` threshold seed rows (INSERT OR IGNORE,
          via `gauntlet.gates.ensure_gauntlet_threshold_rows`).
      Same-day rerun with the default `run_id` is refused (would overwrite results and
      inflate DSR N); pass `--run-id` explicitly to distinguish reruns.

## System invariants (every box, no exceptions)

- [x] **E13 suite** — full `pytest tests/` green: ≥225 passing, no new failures (1 known
      pre-existing flint failure tolerated). `firm/ledger.db` and `firm/market_data.db`
      md5 UNCHANGED by the suite (baselines: 92d35acec49853538b96713619af2e95,
      536aa0b6313e26f71fe2779c38b5b82c — recheck after any sanctioned prod write like E12,
      which IS allowed to write gauntlet rows to prod ledger; re-baseline then).
- [x] **E14 fresh-eyes review** — independent reviewer agents over engine math, DSR math,
      allocator invariants, lookahead/leakage; every real finding bug-looped (RED→GREEN) to zero.
- [x] **E15 commit** — clean commit series, tracked tree clean.

## Discipline (binding on every build agent)

- RED-first per CLAUDE.md bug loop; new code lands with failing-test-first evidence.
- python3.11 (`/opt/homebrew/bin/python3.11`); tests use temp DBs, NEVER `firm/ledger.db`.
- Never set `KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST`. Never touch `ANTHROPIC_API_KEY`.
- Thresholds/fees come from tables (`risk_limits`, `fee_schedule`), not constants.
- Surgical changes (Karpathy rules); new code in `gauntlet/`/`risk/`, v1 modules adapted in place.
