# Prereg — Alt cross-sectional nearness-to-high (George–Hwang) — 2026-06-13

**Researcher:** researcher_so
**Theme:** cross-sectional anchoring momentum (52wk-high factor). NOT beta (BAB booked),
NOT carry (dead), NOT residual reversal (PCA booked), NOT raw past-return momentum (decayed/dead).

**Claim (one sentence):** Among liquid alt perps, names trading nearest their trailing-N-day
high earn higher subsequent returns than names far below their high; long top-K nearest /
short bottom-K farthest, dollar-neutral, weekly rebalance.

**Signal:** nearness_i = close_i / max(high_i over last N days). Rank desc. Long highest nearness,
short lowest. This is George & Hwang (2004) 52-week-high momentum — two names with identical
past return can have different nearness, so it is mechanically distinct from JT momentum.

**Mechanism:** anchoring + under-reaction. Perp/retail traders anchor to the salient recent
high (a high-watermark / round-number reference where stops and take-profits cluster). When a
name pushes toward its high on good news, traders are reluctant to bid it decisively past the
anchor, so price under-reacts and drifts up over subsequent days. Names far below their high are
anchored down and stay depressed. Leverage-seeking perp flow amplifies the anchor (liquidation
clusters at prior highs). Arbing it requires a multi-leg dollar-neutral alt-perp book carrying
funding cost — small-capacity, so large desks do not fully compete it away.

**Why persists:** behavioral (anchoring is a sticky, well-documented bias) + capacity
(alt-perp basket arb is funding-laden and small-capacity).

**Pre-registered variants: 6 (HARD CAP).**
  window_days ∈ {60, 90, 180} × K ∈ {3, 4}. rebalance fixed 168h, gross fixed 0.40, panel fixed.
  Bonferroni n=6 → per-test t ≈ 2.6.

**Pre-registered windows (frozen before touching data):**
  IS:  2023-11-01 → 2025-03-01
  OOS: 2025-03-01 → 2026-03-15   (end ≥ 90d before today 2026-06-13)
  Report oos_sharpe from the OOS-window bridge run. Require both IS and OOS net > 0.5,
  same sign, trades ≥ 50 OOS, turnover 20–500x, dd vs ~20–25% rail. Else DO NOT submit.

**Dup risk flagged:** vs residual-momentum (booked). Will check sign/horizon distinctness;
disclose honestly. If OOS collapses or it mirrors resmom, abandon.
