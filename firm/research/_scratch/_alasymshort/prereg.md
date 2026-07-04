# Prereg — alt asymmetric short-trend transfer (researcher_alice, 2026-06-19)

Claim: alt-perp time-series trend is one-sided. SHORT leg of a multi-week
downtrend pays (forced de-leveraging of crowded longs + token-unlock supply +
short COLLECTS positive funding); LONG leg is funding-taxed and dead. Short an
alt only while in a 336h downtrend, vol-scaled, flat otherwise.

Prior art in firm: sig_arbasymshort (ARB) submitted, net 1.015/true-OOS 0.796.
Memory says edge is ARB-concentrated; AVAX/BNB/LINK/OP/SEI failed OOS<0.5.
UNTESTED names = white space. This prereg tests the transfer to untested names.

FIXED params (copied from arbasymshort, NO tuning): T=336h, V=168h, tv=0.50, cap=2.0.
Pre-registered name set (exactly 5, no more): INJ, TIA, SUI, PYTH, XRP.
related_signals_tried = 5.

OOS rule: end = 2026-03-21 (>=90d before today 2026-06-19). Headline = bridge
full-window rf-adj oos_sharpe on clean single-name window 2023-11-01..2026-03-21.
For the winner only: run a true post-IS holdout split (IS first half, OOS second
half) to confirm no sign-flip. Submit at most ONE name, only if net >=0.5 both
halves and reproducible across 3 fresh processes.
