# Pre-registration — alt cross-sectional long-horizon reversal
Date: 2026-06-21  Researcher: alice

## Claim
Across the liquid alt-perp cross-section, the trailing multi-week return predicts
NEGATIVE next-week return: long the worst-trailing-performers, short the best,
dollar-neutral, weekly rebalance. Net of 5bp taker fees + HL funding, positive
Sharpe in BOTH date-halves (not a one-regime artifact).

## Theme
Cross-sectional REVERSAL (contrarian). Distinct from: trend/residual (last-3 blocked),
xsect momentum (booked+dead), carry (dead), BAB (booked), calendar (saturated).

## Mechanism
Perp leverage chasers crowd recent winners (rich funding, overshoot); recent losers
oversold by forced de-risking. Capacity-constrained basis/LP desks reconverge the
dispersion over a multi-week unwind. Behavioral overextension + capacity friction.

## Markets (exclude SUI/AVAX = last-3 blocked; SOL short/stale)
ARB BNB DOGE LINK XRP OP INJ TIA WIF SEI  (10 names, full 2.6y history)

## Pre-registered variants (CAP = 6, will not exceed)
formation in {336h, 504h, 720h} x K in {2, 3}.  hold/rebalance = 168h fixed.
gross_frac chosen post-hoc only for dd-rail compliance, NOT counted as a search dim.

## OOS
Full window 2023-11-01 -> 2026-06-10 split by date at midpoint. Report BOTH halves.
Bridge is source of truth; numpy scan is screen only.

## RESULT — NO SUBMISSION (2026-06-21)
Pre-registered long-horizon xsect reversal: gross Sharpe NEGATIVE all 6 variants
(form336/504/720h x K2/3 = -0.28..-1.33; momentum is the live sign, reversal loses).
Exploratory short-horizon reversal (24/48/72/168h x hold24/48): regime-flippy, never
both-halves+ (24h/24h +0.59 H1 / -0.59 H2; 48-72h negative H1 / positive H2). All GROSS,
pre-fee. Net would be worse.
Inverse (momentum) is gross-positive both halves on 10-name ex-AVAX/SUI panel but (a) it
is the booked/known-dead-OOS theme, (b) switching to it after seeing data = p-hacking.
Did NOT submit. Allowed-theme space (reversal/calendar/carry/BAB/vol/micro/basis/event)
all dead, booked, or data-blocked. Escalate for new data or theme unblock.
