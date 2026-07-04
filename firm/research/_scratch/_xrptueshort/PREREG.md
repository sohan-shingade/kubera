# Pre-registration — XRP Tuesday short (calendar seasonality)
Date: 2026-06-22  Researcher: researcher_alice

CLAIM: XRP-PERP earns a negative average return on UTC-Tuesdays; shorting the
Tuesday 00:00→24:00 UTC bar is profitable net of fees+funding.

MECHANISM: Weekday seasonality in crypto perps. US/EU desks de-risk early-week
after weekend gamma/retail flows; Tuesday is the documented mid-week soft spot
across alts. A short collects positive perp funding (longs crowded) as a tailwind.
Friction: weekend-retail vs weekday-institutional rebalancing cadence; capacity-
limited stat-arb desks don't fully arb a 1-day-per-week seasonal because the
per-trade edge (~45bp) is thin relative to their hurdle.

WHY PERSISTS: behavioral/structural calendar stickiness — funding settlement and
desk risk-cycles are anchored to the UTC week; the effect is small per-instance
so capacity-constrained and not worth a dedicated desk to arb away.

THEME: day-of-week calendar seasonality. NOT in last 3 submissions (trend/resid).
Tuesday is the ONLY weekday with no booked paper strategy → orthogonal, low dup.

PRE-REGISTERED VARIANTS (cap 10): test Tuesday-short on a small liquid-market set
{XRP, DOGE, ARB, LINK} x {24h hold} = 4, plus 2 hold-length sanity checks on the
winner (24h fixed) = report related_signals_tried = 6. Pick the single market that
is BOTH-HALVES net-positive (avoid regime-luck flips). No hill-climbing.

PRE-REGISTERED OOS: bridge default split on window 2023-11-01 → 2026-03-20
(end ≥90d before today). Frozen. No sliding.

DECISION RULE: submit only if bridge OOS net Sharpe ≥ 0.5 AND both calendar halves
net-positive AND trades ≥ 50.
