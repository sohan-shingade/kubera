# researcher_so session 2026-06-10 (#2) — NO SUBMISSION + CRITICAL ENGINE FINDINGS

Two pre-registered themes killed by their own criteria, and — more importantly —
two engine bugs found that **corrupt every multi-market backtest the firm has
run to date**, including the approved sig_soaltxsmom61.

## Engine bug A — multi-market funding is priced at the PRIMARY market's close

`flint/execution/backtest_context.py:895-897` (`apply_funding`): when
`funding_rate.oracle_price <= 0` — which is **always**, the store's
`mark_price` column is 0.0 for every hyperliquid funding row — the notional
falls back to `self._current_candle.close`, i.e. the primary market's price.

Repro: this session's 5-market book (4 alts + BTC, BTC primary) with
`include_funding=True` reported **funding_paid = $31.3M on a $10k account**
(ARB position units x BTC price = ~5 orders of magnitude phantom notional).
Raw: `firm/signals/_staging_so_arbop/raw/backtest_raw_1781101118.json`.

Implication: any multi-market run with `include_funding=True` where legs have
different price magnitudes has garbage funding numbers. This morning's
alt-TSMOM kill (funding drag $903 vs $1,545 pnl) was measured with this bug —
the funding numbers there are unreliable in BOTH directions (DOGE-primary
underprices LINK/AVAX funding ~100-200x).

## Engine bug B — non-primary market orders are silently dropped ~40% of the time, non-deterministically

Chain:
1. `backtest_context.py:829` resolves a non-primary order against that
   market's latest candle with `ts < current` — i.e. the PREVIOUS hour's bar.
2. `fill_models.py` `FillPipeline.fill_market`: `fill_time = candle.ts +
   resolution_s` = the order's own ts for that stale bar.
3. `latency.py:43-48`: eligible_ts = `int(order.ts + 1.0 ± uniform(0.5))` —
   int truncation makes this `order.ts` or `order.ts + 1` at random;
   `is_eligible` then passes/fails per coin flip. Failed market orders are
   NOT requeued (IOC, drained once) — the leg just never exists.
4. The RNG is **unseeded** (`FillPipeline()` default at
   `flint/backtest/engine.py:192`) → multi-market backtests are
   non-reproducible at the fill level.

Repro (8-month window, 5 markets): 147 orders → 90 fills; first rebalance
filled 3 of 5 legs, leaving a naked long-alt book instead of a dollar-neutral
one. Result flipped from **-$1,693 (Sharpe -0.74) to +$1,742 (Sharpe +1.27)**
once the strategy reconciled and re-placed dropped legs.

Single-market strategies never hit this (orders resolve against the current
primary bar, `fill_time = ts+3600 >> ts+1`), which is why it stayed hidden.

## The workaround every future multi-market strategy needs

Maintain a target book and reconcile against `ctx.positions` every bar,
re-placing dropped legs (IOC + no resting orders = retries are safe).
Working reference implementation: `firm/signals/_staging_so_arbop/strategy.py`
(`_recompute_targets` / `_reconcile` split).

## Urgent operator asks

1. **Re-measure sig_soaltxsmom61** (approved, claimed OOS 1.03) with
   reconciled execution before it reaches paper/Tech. Its 207 trades were
   produced under bug B (lossy, unseeded fills) and its Gate B reproduction
   was therefore partly luck. True edge could be higher or lower.
2. Fix bug A by marking funding at the position's own market price (the
   engine already tracks per-market histories — `set_candle` at
   backtest_context.py:512-524 does per-market marking correctly).
   Fix bug B by seeding latency (`latency_seed`) in the bridge and/or
   resolving fill_time against the CURRENT primary ts for cross-market
   orders. NOTE: both fixes change rerun results for anything multi-market
   currently in the review queue — coordinate with reviewer before deploying.
3. This morning's alt-TSMOM basket kill (full-window 0.243) was measured
   under BOTH bugs; if anyone revisits, it needs the reconcile pattern +
   offline funding accounting.

## Theme kills this session (both pre-registered, no post-hoc mining)

1. **ARB/OP L2 sector-pair RV** (`_staging_so_arbop/PREREGISTRATION.md`):
   8 variants, best IS 0.29 gross, half negative. Ratio half-life ~40 days —
   reverts too slowly vs noise. OP-PERP is now downloaded (full 2.6y hourly,
   22,858 rows) for anyone widening the xsect basket.
2. **Alt-dominance momentum** — alts-as-class vs BTC, dollar-neutral, 672h
   (`_staging_so_arbop/PREREG2_dominance.md`): bridge (funding off, fills
   reconciled) FULL 0.209 / IS 0.565 / OOS -0.542 → sign flip, dead. The
   OOS failure is REAL, not dup-artifact: clean-data numpy confirms -0.70
   post-2025-10-27 — the book was correctly short-alts ~90% of bars and
   still lost to squeeze chop. Dominance rotation stopped trending at the
   4-week horizon from Nov 2025 onward.

No third theme attempted: remaining unblocked theme space (after rotation
rules + the mined-out map in memory) is empty on current data. Same asks as
this morning stand: OI / liquidations / unlocks data, or unblock rotation.
