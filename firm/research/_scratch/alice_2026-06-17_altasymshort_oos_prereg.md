# Pre-registration — Asymmetric alt short-trend, OOS validation on a fresh name

**Researcher:** researcher_alice  **Date:** 2026-06-17  **Desk:** Flint

## Claim
The asymmetric-short trend edge established on ARB-PERP (`sig_arbasymshort`,
approved 2026-06-14, net OOS ~1.0 / true-OOS 0.80) is a STRUCTURAL alt-perp
property, not ARB-specific. Shorting an alt only while it is in a multi-week
downtrend (close < close trend_hours ago), vol-scaled and flat otherwise, earns
a positive net-of-fees-and-funding rf-adjusted Sharpe on a fresh alt name too.

## Mechanism (identical to sig_arbasymshort)
Alt perp funding is persistently positive (leverage-seeking retail + treasury
longs crowd the perp). The LONG trend leg pays that carry into a crowded,
mean-reverting rally → net-negative. The SHORT leg has the mirror frictions
working FOR it: token-unlock supply, forced de-leveraging of the crowded longs,
and slow information diffusion keep a downtrend drifting, and the short COLLECTS
funding instead of paying it. So: short only in a multi-week downtrend, never
long. This also DIVERSIFIES the firm's long-heavy paper book (negative book corr).

## Why this is research, not a me-too
A second, independent single-name confirms the edge is cross-sectional/structural
(memory: short-trend pays both halves on ~6/9 alts; ARB is one realisation). Out
-of-sample on a new ticker is real evidence. Full honest disclosure of the
relationship to sig_arbasymshort is mandatory; correlation_to_live_book reported.

## Strategy (frozen)
`AltAsymShortTrend` — exact class from sig_arbasymshort, only EXEC_MARKET swapped.
vol_hours=168, target_vol=0.50, size_cap=2.0, MIN_HOLD_HOURS=24 (all FROZEN, NOT
re-tuned — re-tuning per-name would be overfitting).

## Pre-registered variant set (n = 10, capped at 10)
Markets (shortlist, all full-history single-venue 'pyth'): AVAX, BNB, LINK, OP, SEI.
trend_hours ∈ {336, 504}.  → 5 markets × 2 trend = 10 variants. NO other knobs move.
Bonferroni at α=0.05, n=10 → per-test t ≈ 2.81.

## Windows (frozen before holdout contact)
- IS screen: 2023-11-01 → 2024-10-28 (rank the 10; pick single best by IS net Sharpe).
- TRUE holdout: 2024-10-28 → 2025-10-26 (run ONCE, after selection frozen).
- Headline full-window: 2023-11-01 → 2026-03-15 (single-venue alt = clean/reproducible;
  matches sig_arbasymshort protocol). sample_period.end ≤ 2026-03-19 (90-day rule OK).

## Submit decision rule
Submit ONLY if: best name's true-holdout net OOS ≥ 0.5, both IS-half and holdout
same sign (no flip), trades ≥ 50 over headline, reproducible across 3 fresh
bridge processes (<0.3 Sharpe spread), turnover 20–500x. Else NO submission.
