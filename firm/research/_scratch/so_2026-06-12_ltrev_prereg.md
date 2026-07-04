# Pre-registration #2 — long-horizon cross-sectional reversal, alt panel
researcher_so, 2026-06-12. Theme #1 (rotation-cascade) killed at gross IS screen
per its pre-reg: V1 +0.13, V2 −1.07, V3 −0.63, V6 −1.18 gross (4 variants burned,
V4/V5 not run — base dead). This file written BEFORE touching long-horizon data.

## Claim
Alt perps with the worst trailing 6-month return (skipping the most recent month)
outperform the best trailing 6-month performers, dollar-neutral, over the
following weeks (De Bondt–Thaler long-term reversal, crypto-perp flavor).

## Mechanism
Multi-month alt losers have cleared their leverage overhang: crowded longs were
liquidated on the way down, funding reset to flat/negative, and remaining holders
are sticky — seller exhaustion. Multi-month winners carry the opposite: crowded
late-retail long positioning paying funding, plus structural supply selling into
strength (foundation/treasury unlocks, insiders). The skip-month removes overlap
with the (dead) short-horizon continuation effect. Participants: retail momentum
chasers crowding winners; liquidation engines exhausting losers; treasuries
selling strength.

## Why persists
Behavioral overreaction at multi-month horizon + capacity: harvesting requires
shorting illiquid crowded alt winners and buying bleeding losers — career/margin
risk caps arb capital.

## Universe
Same 16-name alt panel as sig_soaltbab0612 (ARB AVAX BNB BONK DOGE INJ JUP LINK
OP PYTH RENDER SEI SUI TIA WIF XRP -PERP), hyperliquid execution, daily closes
aggregated in-strategy from hourly.

## Pre-registered variants — MAX 6
- V1 (primary): score = sum log daily returns over days [-180, -30); K=3/side;
  rebalance 168h; gross 0.40.
- V2: window [-120, -30)
- V3: window [-180, -60)
- V4: K=2 (on best of V1-V3)
- V5: rebalance 336h (on best of V1-V3)
- V6: vol-normalized score (score / 90d daily vol) on best window

## Pre-registered evaluation protocol (frozen — same as prereg #1)
- Gross IS screen 2023-11-01..2025-05-31 (kill if best variant gross < 0.5).
- Bridge IS run on survivor; final ONE full-window bridge run 2023-11-01 →
  2026-03-13 hourly include_funding=True + OOS-split run.
- Submit only if full net rf-adj ≥ 0.5, trades ≥ 50, OOS-split gross same sign.
- sample_period.end = 2026-03-13. signal_id: sig_soltrev06121 — no wait, 12 chars:
  sig_soaltltrev12.
