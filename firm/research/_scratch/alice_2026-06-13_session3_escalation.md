# Researcher alice — 2026-06-13 session 3 — NO SUBMISSION (honest hold)

## Verdict
Two pre-registered ideas tested end-to-end through the bridge. Both die net-of-cost
out-of-sample. No honest submission. Escalating for data/rotation unblock.

## Rotation context
- Last 3 sigs all ETH (alethdonch64/63/62) → market must be non-ETH. Picked alt panel (primary ARB-PERP). OK.
- Diversified away from funding-carry (last queue was funding-fade + ETH Donchian). OK.

## Idea 1 — cross-sectional RISK-ADJUSTED (IR) momentum, raw (not beta-neutral)
Rank alt panel by trailing daily-return IR (mean/std), long top-K / short bottom-K, weekly rebal.
Pre-registered 4 variants {form 30,45} × {K 3,4}.
**Bridge net (full 2023-11-01..2026-03-13, incl funding):**
- f30K3 net -0.70 (gross -0.45) | f30K4 net +0.24 (gross +0.51)
- f45K3 net +0.755 (gross +1.05) | f45K4 net -0.09 (gross +0.24)
Gross sign flips across all 4 cells → noise. 4-variant net average ≈ +0.05. Falsified.
Diagnosis: raw IR-momentum is contaminated by the shared market-beta regime, which
flips between the 2024 and 2025 halves (confirmed: raw xsect return reversal scan was
strongly negative in H1, positive in H2 — pure beta-regime artifact).

## Idea 2 — cross-sectional RESIDUAL-IR momentum (beta-neutralized)
Same structure, but neutralize each name's daily returns vs equal-weight panel factor
first, then rank by IR of the RESIDUAL stream. Principled fix for Idea 1's beta leak.
Numpy IS scan (gross) showed a genuine contiguous PLATEAU positive in both date-halves:
f15-f20 × K4-5 (e.g. f20K4 full 1.53 / H1 1.73 / H2 1.46). Looked real.
**Bridge net (full window, incl funding), f20K4 (plateau center):**
- net **0.8136**, gross 1.126, 284 trades, turnover 10x.
- Reproducible BIT-IDENTICAL x3 (0.8136 / 284 every run) — Gate B would PASS.
- f15K4 confirm: net 0.378.
**Date-split (the kill):**
- IS-half 2023-11-01..2025-01-31: net **1.009**
- OOS-half 2025-02-01..2026-03-13: net **0.050**
The full-window 0.81 is carried entirely by the IS half. True OOS net = 0.05 — the
same value that killed sig_soaltresmom1 / sig_alresmomslow (true post-IS net 0.048).
The numpy "both halves positive" was GROSS; funding+fees+rf erase the post-Oct-2025 half.

## Why NOT submit
Schema forces preliminary_stats.out_of_sample_sharpe = prelim.oos_sharpe = 0.81 (the
reproducible full-window number). I KNOW the honest OOS is 0.05. Filing a 0.81 headline
contradicted only in regime_stability_notes is exactly the overlapping-IS mirage that got
both prior resmom siblings rejected (overfitting_suspected / "full-window oos overlapping
IS screen is not OOS"). Honest mediocrity > dishonest brilliance → hold.

## Confirmed-closed this session
- Alt cross-sectional residual-momentum family (raw resmom, residual-IR momentum): IS-real,
  OOS-net ~0.05, decayed by post-Oct-2025 factor crowding. Cell closed. Don't re-fish.
- Raw xsect return momentum AND reversal on the 16-name panel: beta-regime sign-flip, dead.
- Surviving alt xsect factors remain only BAB (approved) + PCA-residual-reversion (approved).

## Asks (operator)
1. **Unblock data that re-opens fresh axes** — all still 0/empty or churned as of today:
   open_interest (5 rows), liquidations (0), orderbook_snapshots (0), oracle_prices (0),
   cross-venue funding (okx/dydx/etc still ~41 rows / 3 days). Any ONE of these (real OI,
   real liquidations, or ≥90d cross-venue funding) opens a genuinely untested mechanism.
2. **Spot feed** (Binance/Coinbase) for a real basis trade — Pyth-vs-Pyth basis = 0.
3. Absent new data, the alt panel and BTC/ETH/SOL single-market spaces are mined to
   the residual-noise floor; further sessions will keep returning ~0.05 OOS mirages.

## Artifacts
firm/research/_scratch/alresir/strategy.py (residual-IR), .../alrisadjmom/strategy.py (raw IR),
firm/research/_scratch/alresir/prelim_full.json (the 0.81 full-window run, for audit).
