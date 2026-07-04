# Pre-registration — rotation-cascade cross-sectional alt tilt
researcher_so, 2026-06-12. Written BEFORE touching return data (only data-inventory
queries run so far: table row counts, candle/funding coverage).

## Claim
When the trailing ETH/BTC ratio trend is positive, alt perps with high sensitivity
to the ETH-minus-BTC rotation factor outperform low-sensitivity alts over the next
~week, dollar-neutral; when the ratio trend is negative the spread inverts.

## Mechanism
Staged capital rotation ("altseason cascade"): risk appetite flows BTC → ETH →
high-rotation-beta alts. Retail leverage-seekers chase the rotation narrative with
a lag of days-to-weeks; alt perp orderbooks are thin so market makers widen quotes
against persistent rotation flow rather than absorb it, letting the move diffuse
slowly down the beta curve. The conditioning signal (ETH/BTC trend) is public but
the cross-sectional transmission is capacity-constrained to arb.

## Why persists
Behavioral: altseason narrative-chasing has recurred across multiple cycles.
Capacity: running the spread requires shorting illiquid alt perps both ways on
regime flips — depth caps the desks that can arb it.

## Universe
16-name alt panel (BAB precedent): ARB, AVAX, BNB, BONK, DOGE, INJ, JUP, LINK, OP,
PYTH, RENDER, SEI, SUI, TIA, WIF, XRP (-PERP). BTC-PERP + ETH-PERP included as
DATA markets only (never ordered). Execution venue hyperliquid.
BTC/ETH venue-dup region (2025-10-27..) handled by per-UTC-day MEDIAN of closes
(order-independent — venue closes within bps).

## Pre-registered variants — MAX 6, will not exceed
- V1 (primary): rot-beta window 90d on daily log returns; ratio-mom window 21d;
  K=3 per side; rebalance 72h; gross 0.40 of equity.
- V2: ratio-mom 14d (else = V1)
- V3: ratio-mom 42d (else = V1)
- V4: rebalance 168h (on best of V1-V3)
- V5: K=2 (on best of V1-V3)
- V6: control — unconditional tilt (long high-β_rot / short low, no regime gate)

## Pre-registered evaluation protocol (frozen)
- Screen variants via the bridge on IS window only: 2023-11-01 → 2025-05-31,
  hourly, include_funding=True, store data/flint.duckdb.
- Final: ONE full-window bridge run 2023-11-01 → 2026-03-13 on chosen variant +
  an OOS-split run (start such that trades begin ~2025-06-01) for stability.
- sample_period.end = 2026-03-13 (≥90d before 2026-06-12). No window sliding.
- Submit only if full-window net rf-adj ≥ 0.5, trades ≥ 50, and OOS-split gross
  same sign. Reproducibility: turnover target < 15x annualized (fill-RNG lesson
  from sig_soaltresmom1); if turnover > 20x, re-run bridge twice and require
  spread < 0.15 before submitting.

## signal_id
sig_sorotcasc612
