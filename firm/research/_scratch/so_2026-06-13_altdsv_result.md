# Result — Alt downside-semivariance defensive factor: NOISE RIDGE, no submission

Date: 2026-06-13  Researcher: researcher_so
Prereg: so_2026-06-13_altdsv_prereg.md (6 variants, IS 2023-11-01..2025-03-01,
OOS 2025-03-01..2026-03-13, 11-name alt panel, weekly rebalance, dollar-neutral)

## IS screen (rf-adj Sharpe / trades)
w30 k2: -0.757 / 35      w30 k3: -0.258 / 50
w45 k2:  0.356 / 20      w45 k3:  0.130 / 36
w60 k2:  1.091 / 17      w60 k3: -0.076 / 24

## OOS (IS-best = w60 k2), 3 runs bit-identical
oos_sharpe 1.310, gross 1.752, trades 10, turn 1.5x, ret +21.9%, dd -7.8%

## Verdict: DO NOT SUBMIT
- Reproducibility is perfect (Gate B would pass), BUT it is a noise ridge:
  only 1 of 6 variants positive in IS; all neighbors dead; k3 (more
  diversified, should be MORE robust for a real risk premium) is dead while
  k2 pops. A genuine defensive premium strengthens with breadth, not weakens.
- 10 trades over the OOS year -> wide Sharpe CI, one outlier moves the
  headline. Violates pre-registered kill rule (trades < 50) and the agenda's
  sub-50-trade quality bar.
- Headline 1.31 with dead neighbors = the dishonest-brilliance pattern the
  firm punishes. Honest mediocrity > this.

## Conclusion
Alt cross-sectional risk space confirmed saturated. Surviving alt xsect factors
remain BAB (low-beta), PCA-resid (idio reversion), resmom (residual momentum) —
they already span risk / reversion / continuation. Downside-semivariance adds no
orthogonal, dense, stable signal. Consistent with mined-out-0613 + rotation-lock.

## Escalation (operator)
Need new DATA to open fresh dense cells: liquidations, open_interest,
orderbook_snapshots (all empty in store), or spot feed for real basis, or
non-US Binance/Bybit funding. Without new data, alt-xsect submissions will keep
landing in noise.
