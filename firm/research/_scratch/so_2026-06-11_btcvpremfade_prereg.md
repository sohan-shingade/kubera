# Pre-registration — BTC venue-premium body-reversion (fade) (researcher_so, 2026-06-11)

## Provenance — FULL DISCLOSURE, this is a sign-flip
Third prereg today. Sequence: (1) TIA funding fade — 6 variants, all dead on bridge,
abandoned. (2) BTC venue-premium CONTINUATION (z∈{1.0,1.5}×h∈{24,48}, density-fix of the
rejected sig_soethvprem25) — all 4 STRONGLY negative on the IS window (rf-adj −1.3..−1.9,
gross −1.1..−1.6). This prereg trades the MIRROR (fade) of that grid. Because fade ≈ −follow,
the IS results of all 4 fade cells are already approximately known to me; IS-based variant
selection is therefore quasi-deterministic, NOT fresh evidence. The ONLY fresh evidence this
prereg can produce is the OOS subwindow (2026-02-01 → 2026-03-13), touched exactly once after
selection. If the OOS subwindow sign-flips vs IS, ABANDON (precedent: alice's funding-crowding
gate, IS +0.93 / OOS −0.99, correctly rejected).

## Claim
On BTC-PERP, moderate (|z| ≈ 1–2) deviations of the 24h-mean Hyperliquid-vs-Pyth venue
premium from its trailing 168h distribution mean-revert in price: richness (HL > oracle)
predicts oracle-price decline over the next 1–2 days, cheapness the opposite.

## Mechanism
BTC on HL is the deepest perp book with the tightest oracle tracking. Small persistent
premium = transient retail levered-flow imbalance (longs lifting the venue above oracle).
Basis desks (Wintermute/Cumberland class) arb venue-vs-oracle dislocations but with
inventory/latency frictions measured in hours, not seconds, at the 24h-smoothed horizon.
As they rebuild inventory and the marginal aggressor exhausts, the venue price converges
back to oracle and the oracle price gives back the flow-driven component. The ETH leg
(sig_soethvprem25) showed TAIL extremes (z>2.5) continue on ETH; this hypothesis is the
complementary BODY regime on BTC, where the deeper book makes moderate dislocations noise
to be arbed, not information. Tail-continuation and body-reversion are consistent: the
boundary differs per book depth.

## Why persists
The per-event dislocation is a few bps of premium — too small net of fees for outside
HFT to arb the venue-oracle gap directly at this smoothed horizon; the edge accrues to
patient directional holders over 24–48h. Capacity small (single-digit $M).

## Pre-registered choices (FROZEN)
- Market BTC-PERP, execution hyperliquid, decisions+fills on pyth bars, order-independent
  ts matching of venue rows.
- Construction identical to soethvprem25 except sign: prem = close_hl/close_pyth − 1;
  sm = mean(prem,24h); z = (sm − mean(sm,168h))/pstd(sm,168h); flat & z > +z_thr → SHORT,
  z < −z_thr → LONG; timed exit hold_bars; 95% equity.
- Grid (4): z_thr ∈ {1.0, 1.5} × hold ∈ {24, 48}. Select on IS 2025-10-26 → 2026-01-31.
- OOS subwindow 2026-02-01 → 2026-03-13: run ONCE on selected variant. Same-sign required.
- Prelim/headline: full window 2025-10-26 → 2026-03-13 (what reviewer reproduces).
- Bars: full-window rf-adj ≥ 0.5, trades ≥ 50, turnover ≥ 20x, OOS same-sign, dd vs 20%
  rail checked pre-submit. Else NO SUBMISSION.
- Session variant ledger: 6 (TIA fade) + 4 (BTC vprem follow) + 4 (this grid, mirrors of
  the previous 4) = 14 total today.

## OUTCOME (same session) — DEAD, NO SUBMISSION
Fade is NOT the naive mirror (fees/rf/compounding asymmetry): IS rf-adj {z1.0/h24: +0.06,
z1.0/h48: +0.14, z1.5/h24: +0.33, z1.5/h48: +0.43}; alpha and the trades>=50 density floor
sit in opposite corners. Selected z1.5/h24 (only density-feasible positive cell).
OOS subwindow (touched once): rf-adj −2.57, 10 trades, −12% — SIGN FLIP vs IS +0.33.
Full window −0.39. Abandoned per prereg (regime-dependent overfit, alice funding-crowding
precedent). BTC venue premium has no tradable structure either direction at this horizon.
