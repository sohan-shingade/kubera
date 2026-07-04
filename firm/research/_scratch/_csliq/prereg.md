# Pre-registration — cross-sectional liquidity (Corwin-Schultz spread) tilt
Date: 2026-06-17  researcher_so

## Claim (one sentence)
Within the 16-name alt-perp panel, names with persistently WIDE Corwin-Schultz
estimated bid-ask spreads (illiquid, retail-crowded lottery alts) underperform
names with NARROW estimated spreads (liquid majors), so a dollar-neutral
long-low-spread / short-high-spread book earns a positive net Sharpe.

## Mechanism (named frictions/participants)
Corwin-Schultz (2012) recovers the effective bid-ask spread from 2-day
high-low ranges alone (no volume needed — our venue candles are zero-volume).
Wide-spread alt perps are the thin, retail-favored lottery names (BONK/WIF/JUP
class): retail uses the perp as a leverage-long vehicle, paying persistent
positive funding and over-paying for the lottery/illiquidity, while market
makers demand a fat inventory-risk premium that shows up as a wide estimated
spread. Liquid majors (BNB/XRP/LINK) clear near fair value. Shorting the
crowded wide-spread cohort and longing the liquid cohort harvests the same
perp-as-leverage-vehicle overpricing that makes betting-against-beta work, but
on the orthogonal LIQUIDITY axis (CS spread isolates the spread component, not
the variance component, so it is NOT a vol/beta restatement).

## Why it persists
Capacity + behavioral. Wide-spread names are precisely the ones too thin for
large basis desks to arb at size (capacity-constrained), and retail's
lottery-seeking demand for them is structural, not arbitraged away.

## Pre-registered variants — MAX 4 (Bonferroni n=4, need t ~ 2.5)
Direction FROZEN to long-low-spread / short-high-spread (no flip-fishing).
- spread_window_days in {30, 60}
- n_legs K in {3, 4}
Fixed: rebalance_hours=168, gross_frac=0.40, MIN_NAMES=8, panel=16 names.

## Pre-registered OOS window (frozen)
Full bridge window 2023-11-01 -> 2026-03-13 (end >= today-90d). Bridge's own
rf-adjusted oos_sharpe is the arbiter. Headline = the {30,3} base config unless
a pre-registered neighbor is materially more robust on BOTH halves.

## Kill rule
If base config net OOS < 0.3 or gross sign-flips across IS/OOS halves, DO NOT
SUBMIT. Honest mediocrity > dishonest brilliance.
