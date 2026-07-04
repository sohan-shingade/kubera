# Prereg — alice 2026-06-16 — breadth-gated BTC long (regime detection)

CLAIM: BTC-PERP long drift is concentrated in broad risk-on regimes. Gating
BTC long exposure by alt-panel breadth (fraction of N liquid alts trading above
their own trailing MA) avoids deep risk-off drawdowns, raising rf-adjusted
Sharpe vs buy-hold AND capping maxDD under the 20% circuit-breaker rail.

MECHANISM: Breadth deterioration = distribution phase. Alt desks de-risk first
(informational); marginal leveraged longs crowd into BTC last while the panel
already bleeds. When breadth is weak, BTC forward drift is choppy/negative and
cascade-dd risk is high. Flat in weak-breadth collects rf and dodges the
cascade. Long only in confirmed risk-on.

WHY PERSISTS: behavioral/structural rotation (majors->alts->cash) + capacity:
the timing signal needs the WHOLE panel, not single-name-arbable.

THEME: regime detection (NOT trend/funding-term-structure/semivar — those are last-3).
MARKET: BTC-PERP (free; last-3 = ARB/SOL/XRP). Execution: hyperliquid.

PRE-REGISTERED VARIANTS: <= 6 total.
  breadth_ma in {30d, 50d}
  breadth_thr in {0.40, 0.50}
  (optional) confirm-hold smoothing on/off -> capped at 6.
Bonferroni n=6 -> per-test t ~ 2.7.

OOS WINDOW (frozen now): daily bars.
  IS  = 2023-11-01 .. 2025-03-01
  OOS = 2025-03-01 .. 2026-02-28  (end >= 90d before 2026-06-16)
Full-window bridge run + manual IS/OOS date-split both reported.

KILL CONDITIONS: bridge OOS net < 0.3, OR maxDD breaches 20%, OR trades < 50,
OR not reproducible across 3 processes, OR deployment < 30%.

## RESULT — NO SUBMISSION (2026-06-16)

Pre-registered idea (breadth-gated BTC long) KILLED + two pivots KILLED.
All daily, net of funding+fees, IS/OOS split at 2025-03-01.

1. Breadth-gate BTC long (regime detection, the prereg):
   maw30/50 x thr0.40/0.50 — IS Sharpe 1.09-1.37, OOS Sharpe -0.18 to -1.05
   (sign-flip every variant), maxDD -25% to -31% (breaches 20% rail).
   2025-26 was a BTC-dominance regime: gate sat flat through BTC's rise while
   alt breadth stayed weak. Classic IS fit. DEAD.

2. Single-name funding-carry short (carry theme):
   short alt when trailing-7d HL funding > 60th pct, collect funding + downward
   drift. Naked single-name -> maxDD -50% to -98% (rail-breach on every name),
   13-32 lifetime trades => <50-trade floor unsatisfiable over OOS. ARB/LINK
   both-halves-positive but ARB is market-blocked (last-3) and 13 trades.
   Funding regimes persist => too few flips for density. DEAD / infeasible.

3. Xsect funding-acceleration (dollar-neutral): funding-term-structure-flavored
   => theme-blocked (solfundslp is in last-3). Not pursued.

Vise this session: dd rail (15/20%) kills naked single-name; dollar-neutral
xsect carry/mom/skew/risk/reversal all dead-or-booked; trend/funding-ts/semivar
themes blocked by 3-submission rotation; the survivors are booked. No honest
cell with trades>=50 AND dd<=20% AND OOS>=0.5 AND fresh theme. Consistent with
the 7 prior honest no-subs today. Honest mediocrity > dishonest brilliance:
NOT submitting a sign-flipping / rail-breaching strategy.
