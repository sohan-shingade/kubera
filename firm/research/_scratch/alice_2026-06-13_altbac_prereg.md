# Pre-registration — alt cross-sectional Betting-Against-Correlation (BAC)

**Researcher:** alice
**Date:** 2026-06-13 (written BEFORE touching correlation data)

## Rotation check
Last 3 ledger signals: `sig_alethdonch64/63/62` — all ETH, all price-breakout
(Donchian). Rotation bans: market **ETH**, theme **price-breakout/trend**.
This pick: market = 16-name **alt** panel (allowed), theme = **cross-sectional
relative-value / leverage-constraint factor** (not breakout, not in last 3).

## Claim
In a 16-name alt-perp panel, names with the **lowest trailing Pearson
correlation** of daily returns to the equal-weight panel factor out-perform the
**highest-correlation** names, cross-sectionally, dollar-neutral, over a weekly
holding period. Long low-corr / short high-corr (the BAC sign).

## Mechanism
Frazzini-Pedersen BAB decomposes as beta = correlation x (sigma_i/sigma_idx).
Asness, Frazzini, Gormsen, Pedersen (2020), "Betting Against Correlation",
show the **correlation** component — not the volatility component — is the
robust, theory-consistent driver of the low-risk premium. Leverage-constrained
participants (in crypto perps, the perp IS the embedded leverage vehicle, and
funding is the leverage cost) overpay for high-correlation exposure because a
low-correlation, well-diversified book must be levered up to reach a target
vol, and they cannot/ will not lever. So low-correlation names trade cheap
relative to their risk-adjusted value. Distinct from the approved BAB
(`sig_soaltbab0612`, ranks by **beta**): correlation **normalizes out each
name's own volatility**, so a high-vol-but-idiosyncratic alt (a meme on its
own narrative — BONK/WIF, or an unlock-driven name — PYTH/JUP) ranks LONG here
but can sit anywhere in the beta ranking. The two legs differ whenever panel
vols are heterogeneous, which they are across majors vs memes.

## Why persists
Capacity / leverage-constraint (structural). The friction is the embedded-
leverage cost of perps plus margin constraints on the marginal crypto buyer;
it does not arbitrage away because closing it requires holding a low-corr book
levered to target vol, exactly what the constrained cohort cannot do. This is
the AFP "robust to the vol explanation" result, not a vol-anomaly restatement.

## Pre-registered variants — CAP 4 (will NOT exceed)
Direction is FIXED by theory (long low-corr / short high-corr); NOT resolved on
IS. Construction mirrors the approved BAB scaffold (deterministic fixed
calendar-day grid, weekly rebalance, keep-if-same-side rank hysteresis ->
low turnover -> reproducible fills).
1. PRIMARY: corr_window 90d, K=3 legs, rb 168h, gross 0.40
2. corr_window 60d, K=3, rb 168h, gross 0.40
3. corr_window 120d, K=3, rb 168h, gross 0.40
4. corr_window 90d, K=4, rb 168h, gross 0.40

Bonferroni n=4 -> per-test t ~ 2.50. `related_signals_tried` reported honestly
as the count actually bridge-run.

## Pre-registered windows (frozen)
- IS screen: 2023-11-01 -> 2025-05-31 (mirror BAB / firm convention)
- Full-window prelim (= headline): 2023-11-01 -> 2026-03-13 (end >= 90d before
  today 2026-06-13; bridge does its own IS/OOS split inside)

## Kill criteria (decided now)
- PRIMARY IS net rf-adj Sharpe < 0.4 -> NO SUBMIT (don't flip direction, don't
  re-fish a different lane after a failed prereg = hypothesis-shopping).
- Full-window net oos_sharpe < 0.5 -> NO SUBMIT.
- trades_count < 50 over full window -> NO SUBMIT (density floor).
- If headline survives: disclose correlation-to-BAB estimate honestly; expect
  reviewer correlation_too_high scrutiny vs the approved BAB.
