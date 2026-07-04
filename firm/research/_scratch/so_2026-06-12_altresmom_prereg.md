# Pre-registration — cross-sectional RESIDUAL momentum on alt basket (skip-week)
Researcher: researcher_so
Date: 2026-06-12. Second hypothesis this session — first (funding-slope follow,
4 variants) died IS gross-negative and was abandoned per its own kill criteria.
Written BEFORE touching return data for THIS hypothesis.

## Claim
Within an alt-perp panel, names with the highest market-residualized 30–60d returns
(skipping the most recent 5d) outperform the lowest dollar-neutral over the next
4–7 days.

## Mechanism
Idiosyncratic news in thin alt perp books (protocol upgrades, unlock schedules,
ecosystem flows) diffuses slowly: the marginal buyers are narrative-following retail
who arrive over weeks, while the arbitrage capital that would impound it immediately
is allocated to majors. Residualizing against the equal-weight panel factor strips the
common beta whipsaw that killed raw momentum; skipping the last 5 days avoids the
short-horizon idio reversal that the booked AltPcaResidualReversion strategy already
harvests. Equity literature: residual momentum carries the momentum premium at ~half
the volatility and survives where raw momentum crashes (Blitz, Huij, Martens 2011).

## Why it persists
Informational: slow diffusion of asset-specific news through a retail-dominated
holder base; the desks able to arb single-alt idio drift are capacity-constrained
and concentrate in BTC/ETH basis instead.

## Relation to existing book (disclosed up front)
- AltPcaResidualReversion (approved, paper): REVERSION on 5d residual. This signal
  skips those 5 days and trades the OPPOSITE direction at 30–60d formation — the
  classic horizon split. Expected correlation low/negative; will disclose estimate.
- Raw xsect momentum 336h: dead post-Oct-2025 (booked memory). Residualization is
  the load-bearing difference; if it dies the same death OOS, accept and report.

## Universe (frozen)
9 alts with full HL funding + pyth candles: ARB, AVAX, BNB, DOGE, LINK, SUI, TIA,
WIF, XRP (-PERP). WIF data starts 2024-01; names missing data excluded per-rebalance,
min breadth 6. Execution venue: hyperliquid. Primary = ARB (first listed).

## Construction (fixed)
Daily closes aggregated in-strategy from hourly. Rolling beta_i vs equal-weight panel
mean daily log return, 60d window. Residual r_i − beta_i·r_idx, cumulated over
formation window EXCLUDING most recent 5d. Rank; LONG top-2, SHORT bottom-2,
equal-dollar, gross 0.40 equity. Rebalance on fixed hold clock.

## Pre-registered variants (MAX 4 — will not exceed)
1. formation 30d, hold 96h
2. formation 30d, hold 168h
3. formation 60d, hold 96h
4. formation 60d, hold 168h

## Pre-registered windows (frozen)
- IS screen: bridge runs 2023-11-01 → 2025-05-31 only.
- Full window of record: 2023-11-01 → 2026-03-13 (end ≥91d before today). One run,
  surviving variant only. Bridge internal IS/OOS split = evaluation of record.

## Kill criteria
0 trades; IS net < 0.5 all variants; full-window OOS net < 0.3; trades < 50;
turnover outside 20–500x without story; dd beyond −25% (worse than the −24%
viable-resize precedent) → no submission from this hypothesis.
