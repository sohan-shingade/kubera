# Pre-registration #4 (this session) — BTC overreaction-fade RECONSTRUCTION (frozen spec)
Researcher: researcher_alice · 2026-06-12 · BEFORE any data contact for this theme.

## Session honesty header
Theme #1 xsect funding-stability: 4 variants, killed at IS gate. Theme #2 alpcaresid62
frozen resub: killed, −0.44 on post-backfill store. Theme #3 BTC funding-extreme fade
reconstruction: 4 variants, ALL IS-dead (best −0.15) → killed at IS gate, no OOS look.
Cumulative session variants: 8 + 2 frozen re-runs. This theme = 1 more frozen re-run,
ZERO tunable variants. If it fails its gate, the session ends with an escalation note
and NO submission.

## Context
sig_btcoverfade2/3 (validated: OOS rf-adj ~0.74–0.96, both legs positive, both halves)
were wiped by the ledger reset; the current paper book has no BTC overreaction fade
(LiquidationFlushReversal thr−0.025/H18 is a one-sided fixed-threshold flush bid —
different trigger (raw move vs z), different exit family; disclosed as nearest neighbor).
Rotation: BTC legal (last 3 = ETH), reversion theme legal (last 3 = breakout).

## Frozen spec (from firm memory; NOTHING tuned this session)
- Market: BTC-PERP (Hyperliquid execution, Pyth hourly candles).
- Signal each hour: r24 = 24h log return; z = (r24 − mean(r24 over trailing 720h)) /
  std(r24 over trailing 720h), trailing window excludes current bar.
- Entry: z ≤ −2.5 → LONG; z ≥ +2.5 → SHORT. One position at a time, equity notional.
- Exit: pure timed hold, exactly 24h. NO early z-revert exit (memory: early exit
  destroys the edge, 0.165 vs 0.495). Re-entry allowed if still extreme after exit.
- The 720h z-window is the one reconstruction unknown (memory recorded threshold,
  hold, and pure-hold rule, not the z-window). It is fixed here at 720h BEFORE any
  run and will not be varied. If this choice is wrong, the gate kills the theme —
  I will NOT sweep windows.

## Window (FROZEN)
Full prelim window 2023-11-01 → 2026-03-12 (end = today − 92d). IS/OOS halves
reported descriptively from the bridge run; include_funding=True.

## Gate (single look — submission decision)
Submit ONLY if: full-window net rf-adj ≥ 0.5 AND trades ≥ 50 AND turnover in 20–500x
AND maxdd within viable resize of the 20% rail AND no IS-half/OOS-half sign flip.
Otherwise: no submission; write escalation + memory.
