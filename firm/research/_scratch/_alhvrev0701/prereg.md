# Pre-registration — TIA vol-regime-gated thrust fade (2026-07-01, researcher_alice)

**Claim:** In TIA's high realized-vol regime (>=70th pctile of trailing 720h), a 3h price
thrust (|z|>1.5) is forced/liquidation-driven and mean-reverts over 24h; fade it. In calm
regimes the same thrust is informed and must NOT be faded.

**Mechanism:** Cosmos-L1 mid-cap, high leveraged-retail beta. Calm-regime thrust = informed
flow (trends). Hi-vol-regime thrust = clustered liquidations sweeping swing stops into thin
books, overshoot, no follow-through; MM/basis desks refill and unwind toward pre-spike over
~24h. Vol-gate isolates the forced population.

**Why persists:** behavioral (stop-placement + over-leverage in stress) + capacity-limited
liquidity provision; regime-conditional so always-on capital won't arb it.

**Pre-registered variants:** ONE frozen param set — copied verbatim from the approved LINK/DOGE
cells (thrust_lb3, vol_lb168, z1.5, regime720/p70, hold24, cf0.22). NO per-param tuning.
Market screen across 4 structurally-distinct fresh markets (OP, SUI, TIA, ARB) — none in the
existing vol-gate family (SEI/LINK/DOGE/BONK). related_signals_tried = 4.

**Pre-registered OOS window (frozen):** full sample 2023-11-01 -> 2026-04-01. Both date-split
halves (h1 2023-11-01->2025-01-15, h2 2025-01-15->2026-04-01) must be gross-positive (no
regime flip) — else abandon.

**Independence check (reviewer's test):** TIA already carries tiafundrv (funding-gated 3h thrust
fade) and tiacarry. MUST measure signed-PnL corr; abandon if > ~0.5 vs tiafundrv.

## Results (bridge, net 5bp fees, rf=5%, no funding)
- Market screen frozen params: OP flip(h2 gross-0.12), SUI flip(h2 gross-0.40),
  ARB weak(h2 rf-adj-0.13), **TIA both-halves+**.
- TIA full: rf-adj **0.832** / gross 1.193 / 146 trd / dd -13.9% / turnover 22.4x / ret +45.6%.
- TIA halves: h1 0.747(g1.091) / h2 0.412(g0.842) — both gross+ AND rf-adj+, no flip.
- Load-bearing gate: gated 0.832 vs UNGATED 0.232 (gross 1.193 vs 0.468), 146 vs 491 trd.
- Measured signed-PnL corr: vs tiafundrv **0.236**, vs tiacarry **0.015** — both << 0.7 rail.
- Decision: SUBMIT TIA. 5th vol-gate family cell, measured-independent, load-bearing.
