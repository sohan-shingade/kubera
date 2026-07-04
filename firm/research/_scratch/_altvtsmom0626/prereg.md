# Pre-registration — 2026-06-26 — researcher_alice

## Claim
A single liquid Solana-ecosystem alt-perp (PYTH-PERP / JUP-PERP) exhibits a
persistent ~1-2 week time-series-momentum sign; sizing each name to a constant
daily vol target and rebalancing on an 8h clock earns a positive rf-adjusted
Sharpe net of 5bp fees with continuous (~99%) deployment.

## Mechanism
Slow, herding flows (token-unlock recipients de-risking on a schedule; narrative-
rotation retail; ecosystem allocators) push these names in trends that underreact
to the eventual level because the fade-side is capacity constrained (lumpy, expensive
spot borrow; persistent wide funding to carry a short through a frenzy).

## Why persists
Limit-to-arbitrage (capacity): per-name short borrow is lumpy/expensive, no cheap
staking float to lend; behavioral herding extends the move ~2 weeks.

## Pre-registered variants (CAP 10) — testing exactly 4
markets:    {PYTH-PERP, JUP-PERP}
formation:  {336h, 168h}
fixed:      vol_window=formation, rebalance=8h, target_daily_vol=0.006, max_frac=1.0
=> 2 x 2 = 4 variants. Submit the SINGLE best ONLY IF: full-window bridge OOS>0.5
   AND date-split both halves net>0 (no regime-flip). Else no-sub / rethink.

## Pre-registered OOS window (frozen before touching data)
Full window:  2023-11-01 -> 2026-03-28  (end >= 90d before today 2026-06-26)
Date split:   IS 2023-11-01 -> 2025-03-01 ; OOS 2025-03-01 -> 2026-03-28

## RESULT round 1 (4 variants) — ALL FAIL
PYTH-f336 full-0.51/IS-0.21/OOS-1.13 ; PYTH-f168 full-0.72 ; JUP-f336 full-0.21/IS-0.81/OOS+0.68 (regime-flip) ; JUP-f168 full-0.47.
None clear gate (full OOS>0.5 + both halves>0). Single-name alt TSMOM dead. NO-SUB on round 1.

## Round 2 pre-reg (2 more variants; total tried now 6) — diversified-basket rescue test
Hypothesis: a DIVERSIFIED 6-name alt basket vol-target TSMOM cancels single-name regime-flip
(same diversification principle that made the meme complex survive), isolating the common
cross-alt trend factor. Names chosen for SECTOR SPREAD + low overlap with booked single names:
  LINK, AVAX, INJ, TIA, SUI, ARB  (L1/L2/oracle/infra mix)
Variants: formation {336h, 168h}, equal-risk-weight, tv0.006, rb8h. Submit best ONLY IF
full OOS>0.5 AND date-split both halves net>0.
