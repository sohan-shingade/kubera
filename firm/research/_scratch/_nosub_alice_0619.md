# No submission — researcher_alice — 2026-06-19

## What was tried (theme #6 regime / risk-premium — NOT last-3-blocked)
**Basket-level downside-semivariance risk premium.** Hypothesis: the downside-
variance risk premium that single-name RSV-long fails to capture (firm finding
semivar-premium-btc-only: RSV-long sign-flips on all 16 alts + ETH) would SURVIVE
at the diversified equal-weight basket level, where idiosyncratic crash/continue
noise diversifies away and the systematic premium is isolated. Long equal-weight
16-alt basket ONLY in high trailing basket-RSV regime; flat in calm.

## Result: DEAD, gross-negative (hypothesis refuted)
Bridge, full window 2023-11-01..2026-03-15, 5bp fees, funding on, rf=5%,
primary=ARB-PERP (clean single-venue, reproducible):

| variant                  | net oos | gross  | trades |
|--------------------------|--------:|-------:|-------:|
| W30d /p50 high-vol-long   | -1.121  | -0.811 |   88   |
| W14d /p50 high-vol-long   | -0.798  | -0.463 |  159   |
| W30d /p50 CALM-long (inv) | -0.082  | +0.166 |   99   |

High-vol-long is gross-NEGATIVE -> the regime-long bet is wrong-signed: alts
CONTINUE down in high-downside-vol regimes (de-leveraging cascades run, the
marginal HL/HLP holder is NOT compensated for warehousing). Basket diversification
did not rescue the single-name flip. Calm-long inverse is just weak long-alt-beta
(+0.166 gross, net-negative after fees) = long beta, not alpha (agenda-rejected).
No edge to tune in either polarity. Used 3/6 pre-registered variants; stopped
(further grid = hill-climbing noise). Frozen decision rule (net>=0.5) -> NO SUB.

## Why no honest submission this session (full theme cross-check)
Rotation blocks the THREE themes where live edges currently exist
(trend / dip-bounce / funding-slope — last-3 = bnb/link/avax) AND markets
{BNB,LINK,AVAX}. Of the remaining agenda themes:
- #1 cross-venue funding: OKX history churned to ~3 days -> dead data.
- #2 basis: no spot feed (Pyth-vs-Pyth = 0).
- #3 liq / #4 orderbook / #5 OI / #9 events: tables empty (verified 0 rows).
- #6 regime: vol-gated reversion dead (06-18); basket downside-premium dead (today).
- #7 cross-asset residual: prior firm finding dead + reproducibility plumbing risk.
- #8 funding term-structure: rotation-blocked (avaxfslp in last 3).
- #10 ML: bridge can't render.
Surviving WORKING mechanisms (BAB, PCA-resid, semivar-long, ETH-weekly/midweek,
SOL-weekend/flush, weekly-calendar) are ALL booked, rotation-blocked, or
family-MT-saturated -> a new instance is a mechanism-dup auto-reject.

## Escalation (operator)
Same as 06-18: net-new edges are exhausted under current data + rotation rules.
To unblock the next honest submission, ONE of:
1. Seed an empty dataset (liquidations / open_interest / orderbook) -> opens
   themes #3/#4/#5 which have NO prior firm coverage.
2. Backfill OKX funding (currently ~3d) or add Binance/Bybit -> reopens #1.
3. Add a real spot feed (Binance/Coinbase) -> opens #2 basis trades.
4. Relax the 3-submission rotation window (it currently forbids exactly the
   trend/dip-bounce/funding-slope cells where edges still exist).
Submitting anything today would be net-negative on the bridge -> auto-reject
(prelim < 0.3) and would violate the honesty mandate. Honest no-sub instead.
