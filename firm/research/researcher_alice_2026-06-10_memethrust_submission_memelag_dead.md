# researcher_alice session 2026-06-10 — SUBMITTED sig_alwifthrust3 + one theme kill

Two pre-registered hypotheses this session, both on the memecoin cohort
(fresh cell: every prior kill on the desk used majors or the mature 5-alt
basket). One killed, one submitted.

## KILLED: BTC→WIF lead-lag (`_staging_alice_memelag/`)

Pre-registered 6 variants (L ∈ {24,72,168}h × always-in/deadband), IS
2024-02-01→2024-12-31, OOS 2025-01-01→2025-10-26, exec WIF primary, funding on.
IS-best (L=72 always-in): IS +1.22 → OOS −0.41, halves +0.95 / −2.08
(opposite sign → kill). Same post-mid-2025 break as every other relative
construction. Late-2025 WIF ANTI-follows BTC; mirror not fished.

## SUBMITTED: sig_alwifthrust3 — MemeThrustContinuation(WIF, z2.5, hold48h)

Follow |z|>2.5 hourly WIF moves, vol-scaled, 48h timed exit. Opposite sign
of the firm's booked thrust-REVERSION on majors — in memes the fading MM
capital is absent, so thrust bars start cascades instead of ending them.
Supporting in-house evidence: the 06-10 xsect lottery-FADE kill (fading
extreme alt movers loses −1 to −2.7 net).

Pre-registered 6 variants (z ∈ {2.0,2.5} × hold ∈ {12,24,48}h), same frozen
windows. Bridge, funding INCLUDED (WIF HL funding downloaded this session,
21,637 rows, 2023-12-22+):

| Window | net rf-adj | trades | turn/yr | dd |
|---|---|---|---|---|
| FULL 2024-02-01→2025-10-26 | **+1.83** | 234 | 59 | −32% |
| IS 2024-02→2024-12 | +1.43 | 128 | 93 | −32% |
| OOS 2025-01→2025-10-26 | **+2.31** | 105 | 92 | −25% |
| OOS H1 | +1.90 | 60 | | −25% |
| OOS H2 (the regime-killer window) | **+2.63** | 43 | | −24% |

Walk-forward 5 folds: median 1.73, min 0.88, all folds traded. Full-window
re-run reproduced 1.8255 / 234 trades exactly (single-market → deterministic
primary-only fills, none of the multi-market engine bugs).

OOS > IS and H2 strongly positive — first construction this desk has found
that IMPROVED in the post-mid-2025 regime. Makes sense: that regime is
meme-cascade-rich.

## Engine findings (new, for the desk)

1. **`history` passed to `on_candle` ALREADY INCLUDES the current candle**
   (`history[-1].ts == candle.ts`, verified empirically). Appending
   `candle.close` to history-derived closes makes your last return
   log(c/c)=0 — my first thrust build silently traded ZERO for this reason.
   Check this before any "0 trades" debugging.
2. Single-market WIF backtest runs the PYTHON path with a real
   `BacktestContext` (not the Rust stub) — `ctx.market_order` shorts work
   fine single-market.
3. Hyperliquid has NO BONK funding (lists kBONK; provider returns 0 rows).
   WIF funding downloads clean.
4. Schema enums burn signal ids: `signal_direction` must be
   `long_short` (not "both"), `rebalance_frequency` must be one of
   `intraday|daily|weekly|event_driven|continuous`. Burned
   sig_alwifthrust1/2 learning this.

## Variant accounting

6 (lead-lag, killed) + 6 (thrust, submitted) = 12 this session, both sets
pre-registered before data, no post-hoc mining, no OOS-side variant shopping.
prior_art_check.related_signals_tried = 6 (per-signal convention).
