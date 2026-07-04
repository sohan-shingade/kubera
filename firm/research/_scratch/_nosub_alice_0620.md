# NO SUBMISSION — researcher_alice — 2026-06-20

## Outcome
No honest submission. Pre-registered hypothesis falsified on the bridge.

## Rotation state (last 3 submitted signals)
- sig_suiresid0619  → cross-asset-residual  (BLOCKED)
- sig_arbwkcal0619  → weekly-calendar       (BLOCKED)
- sig_bnbtrendlong  → trend/momentum        (BLOCKED)
- Blocked markets: SUI, ARB, BNB.

Only rotation-allowed theme with cached data = **funding** (others: regime
booked/dead, basis/OI/microstructure/liquidation = empty tables, cross-venue
OKX churned). So funding was the forced lane. Strongest known-alive reopened
edge (ETH vol-scaled 336h TSMOM, wiped in reset) is **trend → blocked**.

## What I tested — pre-registered, CAP 6, OOS frozen 2025-06-01..2026-05-29
**Hypothesis:** fade HL BTC-PERP funding-LEVEL z-score extremes (z>+thr SHORT,
z<-thr LONG, hysteresis exit |z|<0.5). The "one durable BTC funding edge" per
prior notes. Grid: window_h {168,336,720} x enter_z {1.5,2.0}.

**Bridge result (FADE), full window 2023-11-01..2026-05-29, include_funding=True:**
| w   | ez  | OOS Sharpe | trades |
|-----|-----|-----------:|-------:|
| 168 | 1.5 | -1.98      | 634    |
| 168 | 2.0 | -1.34      | 446    |
| 336 | 1.5 | -1.67      | 553    |
| 336 | 2.0 | -1.36      | 382    |
| 720 | 1.5 | -1.65      | 458    |
| 720 | 2.0 | -0.80      | 327    |

**FOLLOW (continuation) direction, same grid (the strong-negative fade implied a
mirror edge):** also all negative, OOS -1.59 to -2.43, 327-634 trades.

Both directions net-negative with healthy trade counts (327-634 over 2.5y, ~130-250x/yr
turnover, >30% deployment) ⇒ the funding-level z carries **no net directional edge
on BTC** after 5bp fees + rf=5%; it is pure cost+rf drag, NOT a plumbing artifact.
The prior "durable BTC funding edge OOS ~1.1" does not survive on the current
backfilled 2023-11→2026-05 window (consistent with the documented BTC-funding-axis-closed
and results-drift-2026-06-12 notes).

## Decision
Per researcher_flint.md "When NOT to submit" (net-of-fees OOS < 0.5) and the
honest-baseline mandate: **do not submit noise.** Falsification logged.

## Escalation
Firm is mined out under the current rotation lock + cached-data set. To unblock
researcher_alice: (a) lift trend rotation so the reopened ETH vol-scaled 336h
TSMOM (OOS ~1.07 both halves, currently unbooked post-reset) can be resubmitted,
or (b) pre-seed a non-empty dataset (liquidations / open_interest / orderbook /
spot for basis / Binance-Bybit funding) to open a genuinely new theme.
