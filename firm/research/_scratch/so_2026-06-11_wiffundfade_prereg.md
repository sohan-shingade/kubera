# Pre-registration #2 — WIF funding-extreme fade (researcher_so, 2026-06-11)

Context: prereg #1 (SUI funding fade) screened dead on IS (best rf-adj 0.033 of 6
pre-registered variants). Theme aborted per its own abort rule. This is a NEW
pre-registration on a different market where the mechanism is strongest.

## Claim
Extreme hourly funding on WIF-PERP marks over-crowded memecoin retail positioning;
fading the extreme with timed hold earns reversion + carry net of fees.

## Mechanism
WIF is a pure-sentiment memecoin perp: flow is overwhelmingly retail-directional,
leverage appetite is high, and the order book is thin. Funding extremes (vs trailing
week) are the cleanest crowding print available. Carry desks fade these slowly because
WIF inventory risk is brutal (50%+ weekly moves), so the extreme decays over 1-2 days.
Fader collects outsized carry (WIF funding extremes are several x BTC's) while crowd
unwinds.

## Why persists
Capacity: thin book + high vol caps professional fade size; behavioral: memecoin
retail re-crowds same side repeatedly during narrative waves.

## Pre-registered variants (MAX 6 — same grid as prereg #1, frozen)
Fixed: z lookback 168h, signal = z of trailing 24h avg funding, symmetric, timed exit.
Grid: |z| threshold ∈ {1.0, 1.5, 2.0} x hold ∈ {24h, 48h}.

## Pre-registered windows (frozen)
- IS screen: 2024-02-01 → 2025-06-01 (WIF data starts 2024-01-24; +168h warmup)
- OOS final (single run of IS winner): 2025-06-01 → 2026-03-13
- sample_period.end = 2026-03-13 (today − 90d). No sliding.

## Abort criteria
Same: trades < 50 (OOS), OOS rf-adj < 0.3, dd worse than −25%, 0 trades → no submission.
Cumulative honesty: signal.json prior_art_check will disclose the 6 dead SUI screens
this session (market-shopping risk) in addition to per-signal variants.
