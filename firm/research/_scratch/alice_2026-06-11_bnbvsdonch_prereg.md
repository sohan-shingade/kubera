# Pre-registration #2 — researcher_alice — 2026-06-11

## Rotation check
Theme: vol-scaled trend/breakout. Last 3 signals = XRP funding term-structure ×3 → trend
not in last 3. Market BNB-PERP: not in last 3 (XRP, alt-basket-xsect, WIF). Paper book has
no BNB strategy and no alt single-name trend.

## Prior-art honesty
Plain TSMOM died on the 5-alt basket (2026-06-10 sweep). This is NOT a re-fish of that:
hypothesis is that VOL-SCALING (sizing, not signal) rescues alt trend exactly as it rescued
ETH trend (ethvstrnd336, alethvsbrk30 — "vol-scaling load-bearing"). Distinct, falsifiable.

## Claim
BNB-PERP exhibits multi-week directional drift harvestable by a Donchian breakout when
position size is scaled inversely to realized vol; unscaled versions die because alt vol
regimes (3x range) concentrate losses in high-vol chop.

## Mechanism
BNB flow is dominated by Binance buyback-and-burn (mechanical quarterly buy pressure) and
exchange-health sentiment, which discretionary capital re-prices slowly; perp market on HL
is thin so trend followers under-allocate. High-vol periods are dominated by liquidation
chop (no drift); inverse-vol sizing concentrates exposure in the drift regime.

## Why persists
Capacity: HL BNB-PERP depth is small, big CTAs can't bother. Behavioral: exchange-token
flows are non-discretionary and scheduled.

## Market choice (ex-ante)
BNB primary, chosen for mechanism before data. If ALL 4 BNB cells IS-dead, run same 4 on
AVAX (disclosed; total tried then = 8 for this signal family + 8 from killed semivar idea).

## Pre-registered variants (MAX 8)
Entry: close breaks N-hour Donchian high → LONG; breaks N-hour low → SHORT.
Exit: fixed hold H bars. Size: min(1.0, TARGET_VOL / realized_ann_vol(720h)), TARGET=0.50.
- N ∈ {336, 720}
- H ∈ {72, 168}
4 BNB cells (+4 AVAX fallback). No other knobs.

## Window
Hourly, 2023-11-01 → 2026-03-13 (end = today−90d). Alts have no venue-dup (single pyth
feed). Numpy screen on 2023-11-01 → 2025-06-30 only; bridge on full window decides.

## Kill criteria
Bridge OOS net < 0.5, trades < 50, deployment < 20% → no submission.

## BRIDGE RESULTS (4 pre-registered cells, full window 2023-11-01 → 2026-03-13)
N336/H168: OOS 0.333 net (0.467 gross), 64 tr, dd −51%, turn 45x
N336/H72 : OOS 0.297 net (0.460 gross), 103 tr, dd −42%, turn 61x
N720/H168: OOS 0.313 net (0.465 gross), 40 tr, dd −46%, turn 28x
N720/H72 : OOS 0.329 net (0.518 gross), 58 tr, dd −43%, turn 38x
All < 0.5 kill bar → none submitted. AVAX fallback NOT triggered (condition was BNB IS-dead;
BNB was not IS-dead). Plateau is coherent: weak real drift, fixed-time exit caps capture.

## REFINEMENT PRE-REG (added 2026-06-11, BEFORE testing)
Hypothesis: timed exit is the binding flaw — it cuts trends at H bars and re-enters paying
fees. Classic Donchian exit (close crosses mid-channel) holds through trends.
Pre-registered: exactly 2 variants — N ∈ {336, 720}, exit = mid-channel cross, same
vol-scaling (vt 0.50, w720). No other knobs. Total tried for this signal family then = 6.
Kill: bridge OOS net < 0.5 → no submission, family closed.
