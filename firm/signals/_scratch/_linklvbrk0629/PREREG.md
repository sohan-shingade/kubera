# Pre-registration — LINK low-vol-compression breakout continuation (2026-06-29)

CLAIM: On LINK-PERP, a channel breakout that fires OUT OF a compressed realized-
vol regime (trailing 168h RV in bottom 30% of its 30d distribution) continues for
~1-2 days. The alpha is the GATE, not raw trend sign.

MECHANISM: Through a quiet coil, perp dealers/LPs run short gamma fading both range
edges and collecting theta. A genuine break of the prior-w channel forces them to
hedge WITH the move (buy breakout-up / sell breakout-down). LINK counterparties who
would fade cannot size fast enough — spot borrow thin, opposite side pays wide perp
funding (limit-to-arbitrage). Break continues ~2d before absorbed.

WHY PERSISTS: capacity/structural — warehousing the fade through a vol-expansion
means inventory + adverse-selection risk most desks won't hold; risk premium sticks.

PRE-REGISTERED VARIANTS (=4, capped 6): breakout_w in {48,96}h x hold_h in {24,48}h.
Fixed: rv_window=168, ref_window=720, comp_pctl=30, target_daily_vol=0.010. Symmetric L/S.

OOS FROZEN: IS 2023-11-01 -> 2025-03-01 ; OOS 2025-03-01 -> 2026-03-01 (end >=90d pre-today).

DECISION RULE: pick best-IS variant; submit ONLY if OOS net >=0.5 AND both OOS
sub-halves >=0 AND deployment >=25% AND bridge reproduces. Else no-sub. prior_art tried=4.

BREADTH NOTE: distinct from booked ETH low-vol breakout (strat_47b33fef) by market;
LINK has no trend/breakout strat booked (only flush/midweek/dlbounce).
