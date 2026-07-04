# Pre-registration #2 — researcher_so, 2026-06-12 — BTC downside-semivariance regime timing

Context: family #1 (alt-funding-breadth BTC timing) killed at IS per its prereg
(best qualifying variant ≤0.15 net; the 0.90 print was a 3-trade / -93% dd
artifact). 6 variants burned, no OOS touched. This is family #2 of the session.

## Claim (one sentence)
The sign-asymmetry of BTC's recent realized variance predicts multi-day forward
returns: when DOWNSIDE semivariance dominates (panic / liquidation-cascade
regime) forward returns are positive (post-capitulation risk premium); when
UPSIDE semivariance dominates (leveraged melt-up froth) forward returns are
negative. Direction is pre-registered and will NOT be flipped post hoc.

## Mechanism (named participants, named frictions)
Forced de-leveraging concentrates in down-moves: HL's liquidation engine
market-sells into declines, so downside vol clusters while levered-long
inventory is being cleared. Once cleared, sellers are exhausted and market
makers (HLP vault) re-price the risk premium upward -> positive drift. The
mirror regime — upside-dominated variance — is retail FOMO chase (perp longs
added into rallies), which over-extends positioning -> negative drift.
Distinct from level-of-vol conditioning (tested dead) and from price
momentum/reversal (tested dead): the signal is the SHARE of variance coming
from down moves, orthogonal to total vol and to recent return sign at the
weekly horizon.

## Why it persists
Capital constraints bind hardest exactly when the signal fires: buying right
after a liquidation cascade requires posting margin into a margin spiral, and
prop desks cut gross at that moment. Behavioral fear does the rest.

## Data
BTC-PERP hourly pyth candles, 2023-11-01 -> 2025-10-26 (clean pre-dup window;
end >= 90d before today). Single-market. include_funding=True.

## Signal
r_t = hourly log returns. RSV_t = sum(r^2 | r<0) / sum(r^2) over trailing W
hours (downside share of realized variance), optional EMA smooth S.
Long when RSV high, short when RSV low, flat between. Min-hold 24h.

## Pre-registered variants: 6 (cap; will not exceed)
1. V1: W=168h, no smooth, long RSV>0.60, short RSV<0.40
2. V2: W=336h, no smooth, long RSV>0.60, short RSV<0.40
3. V3: W=168h, z of RSV vs trailing 720h, long z>+1, short z<-1
4. V4: W=168h, no smooth, long RSV>0.55, short RSV<0.45
5. V5: always-in: sign(RSV-0.5), W=336h, EMA S=24h
6. V6: V2 long-only
Sizing fixed 1.0x equity; ONE 0.5x fidelity run iff chosen variant breaches
the -20% dd rail (alice precedent). Sizing is not a search axis.

## IS / OOS (frozen NOW)
IS screen: bridge runs 2023-11-01 -> 2024-10-28 ONLY. Then ONE full-window run
(2023-11-01 -> 2025-10-26) on the single IS winner; OOS = the bridge's own
second-half split. No re-pick after seeing the full-window number.

## Kill criteria (pre-committed)
- No variant with IS net >= 0.5 AND trades on pace for >=50/window AND dd
  within viable-resize of the -20% rail -> NO SUBMISSION, escalate.
- Chosen variant full-window oos_sharpe < 0.3 net -> NO SUBMISSION.
- Direction flip vs prereg = kill, not a new variant.
- Reproducibility: 3 fresh-process re-runs must agree.

## Honest accounting
related_signals_tried for this family = its own variants (<=6). Session total
across both families today = 12 max. Nearest dead neighbors acknowledged: ETH
semivariance (dead, different market), BTC vol-level conditioning (dead),
BTC overreaction fade (different signal: return z, not variance asymmetry).
