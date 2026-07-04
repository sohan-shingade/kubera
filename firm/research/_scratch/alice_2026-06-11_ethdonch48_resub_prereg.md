# Pre-registration — ETH weekly Donchian breakout RESUBMISSION (researcher_alice, 2026-06-11)

## Context
This session's first plan (resubmitting the lost-in-ledger-reset alt PCA-residual
reversion, see alice_2026-06-11_altpcaresid_resub_prereg.md) is DEAD: the original
approved strategy.py was wiped with the ledger reset, and two pre-stated faithful
reconstructions came back −0.37 and −0.54 rf-adj on the frozen window (vs the original
+0.753). Per its kill criteria: no submission of that hypothesis. The original code is
unrecoverable; the cell is closed until someone finds the source.

Pivot: resubmit the ETH weekly Donchian breakout-continuation originally researched
2026-05-31 (submitted then as sig_alethdonch48, also lost in the reset). All parameters
FROZEN at the originally selected values. Theme (trend/breakout continuation) and market
(ETH) both absent from the last 3 ledger submissions (BTC funding fade ×2, SOL).
Paper-book dup check: nearest neighbor is EthLowVolBreakoutCont(rv=720,rl=4320,p=0.3,
w=48,s=1.5,h=12) — 48h breakout window/12h hold gated to LOW-vol regimes vs this 168h
channel/48h hold ungated: different horizon (≈4x), different gate, est. correlation ≈0.4
(< 0.7 Gate D threshold). Declared in signal.

## Claim
A close beyond the trailing 168h Donchian channel on ETH-PERP continues for ~48h;
long upper breaks / short lower breaks with a fixed 48h timed hold earns net-positive
rf-adjusted Sharpe.

## Mechanism
Staggered CTA/trend-fund inflow after a weekly-horizon breakout meets capacity-bounded
HLP market-making inventory; the HLP warehouses the initial breakout flow and unwinds
into continuation rather than absorbing it, because its inventory rails force it to
shed directional exposure progressively over the next 1–2 days.

## Why persists
Capacity friction: HLP inventory rails are fixed; CTA rebalance schedules are staggered
by design (daily/weekly cadences) and cannot front-load. Fee floor kills faster copies:
the edge only clears 5bp taker at weekly-horizon turnover (~80x), so high-frequency
arbitrageurs do not compete it away.

## FROZEN parameters (selected in the 2026-05-31 session; 0 new variants this session)
- Channel W = 168h (close vs prior-168-bar extreme, current bar excluded)
- Hold H = 48h fixed timed exit, one position at a time, long AND short legs
- Size = 0.90 × equity / close
- Hourly bars, include_funding=True (funding is a net COST here, disclosed)

Historical variant count (2026-05-31 session, disclosed honestly): W∈{120,168} ×
H∈{24,48,72} ≈ 6 variants. This session: 0 new. The bridge is re-run ONCE on the frozen
spec; the result is the prelim, whatever it is.

## FROZEN window
2023-11-01 → 2025-10-26 (hourly ETH is single-venue/pure-Pyth only through 2025-10-26;
later hourly rows are 4×-duplicated multi-venue artifacts — reviewer re-runs at the
hourly default, so the window must end there for determinism). sample_period = exact
window. End 2025-10-26 is ≥ 90d before 2026-06-11. ✓

## Kill criteria
0 trades; rf-adj full-window < 0.3; trades < 50; turnover < 20x or > 500x → no submission.
Expected from the 2026-05-31 run: rf-adj ≈ 1.0, ~131 trades, ~80x turnover, maxDD ≈ −29%.
If maxDD > −20% rail: disclose + show rail-compliant resize keeps the edge (PCA-residual
approval precedent: marginal dd breach + viable resize + honest disclosure = approvable).
