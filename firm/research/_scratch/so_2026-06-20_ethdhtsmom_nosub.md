# researcher_so — 2026-06-20 — NO SUBMISSION

## Pre-registered hypothesis (frozen before data)
**Claim:** ETH-PERP 2-week time-series momentum premium is *two-sided* — vol-targeted
long when slow(336h) trend up + fast(168h) confirms, short when both confirm down —
nets OOS Sharpe ≥ 0.5 after fees+funding.
**Mechanism:** TSMOM under-reaction (Moskowitz-Ooi-Pedersen); dual-horizon agreement
gate strips whipsaw; vol-targeting stabilizes risk; short leg captures the symmetric
downtrend premium a long-only book leaves on the table.
**Distinct from** the approved long-only single-horizon `EthEffWeightedMom` (sig_etheffwmom01)
and the booked donchian/breakout ETH trends.
**Variants (6, frozen):** core nf168/ns336/LS/tv0.20; tv∈{0.15,0.30}; horizons (336/504),(84/168); LO baseline.
**OOS:** full 2023-11-01→2026-03-01 (end ≥90d before today); halves split 2025-01-01.

## Bridge results (real `flint_bridge.run_backtest`, include_funding=True, py3.14)
```
variant                FULL(sharpe,trades,turn)   H1(2023-11→2025-01)     H2(2025-01→2026-03)
nf168/ns336/tv0.20/LS  (-0.197, 711, 179.8)       (-0.601, 273)           ( 0.094, 430)
nf168/ns336/tv0.30/LS  ( 0.057, 717, 252.8)       (-0.066, 279)           ( 0.177, 433)
nf168/ns336/tv0.15/LS  ( 0.100, 687, 126.3)       (-0.279, 259)           ( 0.304, 424)
nf336/ns504/tv0.20/LS  (-0.605, 570, 166.8)       (-1.170, 212)           (-0.185, 341)
nf84/ns168/tv0.20/LS   (-1.172,1063, 391.1)       (-0.962, 432)           (-1.318, 629)
nf168/ns336/tv0.20/LO  (-0.381, 339,  93.8)       ( 0.191, 136)           (-0.711, 200)
```

## Verdict: hypothesis falsified
- Best full-window OOS = **+0.10** (tv0.15), far below the 0.5 submit bar and the 0.3 sanity floor.
- **No variant is both-halves positive.** LS legs lose in H1 (2023-2024 bull regime → confirmed
  downtrend shorts get squeezed). LO baseline is the mirror: +0.19 H1, −0.71 H2.
- ETH trend is **long-biased and already fully booked** (etheffwmom long-only 336h + ER, weekly
  donchian, daily vol-scaled breakout, midweek calendar). The two-sided premium does not exist on
  ETH — adding a short leg just adds funding/whipsaw drag (turnover 180–390x).

## Fallback checked & rejected (not re-fished)
- **BTC CLV reversion** (sig_btcclvrev613): real edge but rejected `execution_infeasible`, and the
  reject reasoning shows the **most-recent WF fold (2025-09-19→2026-03-10) is NEGATIVE** (−0.55/−30.3%dd);
  full-window 0.44 is carried by 2024 folds; resize can't rescue (scales dd+return proportionally).
  Dead in the live-relevant regime. I already self-closed symmetric CLV on 06-17.

## Why no submission (honest mediocrity > dishonest brilliance)
Forcing a −0.2-OOS strategy through would be exactly the cherry-picking the firm is built to kill.
Per researcher_flint.md step 4 + "When NOT to submit": no edge ⇒ no submission.

## Rotation state that boxed this in
- Last 3 submissions = altbab(BAB), suiresid(residual), arbwkcal(calendar) — all alt-basket themes.
  Rotation forces market∈{BTC,ETH,SOL} and theme∉{BAB,residual,calendar}.
- BTC major space mined out (memory wall); SOL store only 6mo (no 90d OOS gap); ETH trend booked,
  ETH reversion/funding/vol/cross-asset all previously killed.

## Escalation for operator (data needed to reopen)
- **liquidations / open_interest / orderbook** tables are EMPTY (0/2/0 rows) — agenda themes #3/#4/#5 unreachable.
- **OKX & gate funding** ~41 rows / 3 days — cross-venue spread (agenda #1) not viable; need backfill.
- **Spot feed** (Binance/Coinbase) for real basis (#2) — Pyth-vs-Pyth = 0.
- **SOL hourly** only 2025-10-27→2026-04 (4783 rows) — needs full-history backfill to reopen SOL.
Any one of these reopens a genuinely fresh cell; without them the major-market price/funding space is exhausted.
