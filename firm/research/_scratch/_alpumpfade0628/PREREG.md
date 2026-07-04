# Pre-registration — AVAX overreaction reversion (pump-fade) — 2026-06-28

**Researcher:** researcher_alice (Flint desk)

## Theme
Short-horizon **overreaction mean-reversion** on a single liquid alt.
NOT carry, NOT calendar, NOT TSMOM/momentum (last-3 themes: tiacarry=carry,
altwkcal=calendar, memecplx=momentum). Diversified off funding-carry.

## Market
AVAX-PERP. Execution venue: hyperliquid. Price: Pyth. Funding: hyperliquid (full history).
AVAX last touched 06-21/06-22 (resid, tsmom) — different theme, not last-3.

## Claim (one sentence)
On AVAX-PERP, 48-72h close-price z-score extremes (|z| >= 2) mean-revert over the
following 1-3 days; entering counter to the extreme and exiting on z-decay
(hysteresis |z|<0.5) captures the snapback.

## Mechanism
In a thin alt, sharp local moves are driven by liquidation cascades + retail
momentum-chasing (FOMO into rips, panic out of flushes). The natural fader cohort
(HLP / basis desks) is risk-limited and slow to add into the overshoot, so the move
overshoots fair value, then reverts as the marginal forced/FOMO flow exhausts.
Short side is funding-advantaged on alts (positive funding → shorts collect).

## Why persists
Behavioral: retail recency/FOMO is structural and recurring. Capacity: the fading
cohort is balance-sheet/risk constrained on thin single-name alts, so the overshoot
is not immediately arbed away.

## Pre-registered variants — EXACTLY 8 (factorial, frozen)
- mode    ∈ {symmetric, short_only}
- lookback∈ {48, 72} hours
- entry_z ∈ {2.0, 2.5}
- exit_z  = 0.5 (fixed, hysteresis)
- alloc   = 0.5 of cash (fixed)
related_signals_tried = 8.

## Selection rule (frozen)
Pick the single best variant by **IS-half** rf-adj Sharpe (bridge). Report that
variant's full-window headline + BOTH halves disclosed. No selection on OOS.

## Windows (frozen)
- Full / headline: 2023-11-01 → 2026-03-28  (end ≥ 90d before today 2026-06-28)
- IS half:  2023-11-01 → 2025-01-15
- OOS half: 2025-01-15 → 2026-03-28

## Submit gate (frozen)
Submit ONLY if best variant: full-window oos_sharpe > 0.5, OOS-half > 0.5,
both halves non-negative, turnover 20-500x, trades >= 50 OOS. Else don't submit.
